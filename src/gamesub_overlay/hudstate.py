"""Turn backend events into the `hudState` object consumed by upstream Hud.qml.

A port of the caption/music/police handling in Veyra's GameSubController.cpp and
the state assembled in Veyra's Main.qml (gameSubHudState), without the video player.
"""

import json
from pathlib import Path

from .capture import clock_us
from .config import Settings

KINDS = {'radio': 'radio', 'music': 'radio', 'podcast': 'podcast', 'police': 'police', 'npc': 'npc'}
# backend source_kind -> recognition library it comes from
LIBRARY_OF = {'radio': 'radio', 'podcast': 'radio', 'music': 'music', 'police': 'police', 'npc': 'npc'}


def load_custom_layout(path: str):
    if not path:
        return None
    try:
        p = Path(path)
        if p.stat().st_size > 16 * 1024:
            return None
        layout = json.loads(p.read_text('utf-8'))
    except (OSError, ValueError):
        return None
    if layout.get('version') != 1:
        return None
    modules = layout.get('modules') or {}
    for name in ('dialogue', 'npc', 'lyrics', 'policeStatus', 'policeRadio'):
        placement = modules.get(name)
        if not isinstance(placement, dict) or not all(
                isinstance(placement.get(k), (int, float)) for k in ('x', 'y', 'scale')):
            return None
    return layout


class HudState:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.custom_layout = load_custom_layout(settings.custom_layout)
        # libraries whose lines have no translation in the chosen subtitle language: show the original
        self.original_only: set[str] = set()
        # libraries whose translation must be converted for display (Simplified-only data shown in
        # Traditional Chinese), and the converter
        self.convert_libraries: set[str] = set()
        self.convert = None
        self.clear()

    # -- state ---------------------------------------------------------------------
    def clear(self):
        self.caption = None             # dict for QML or None
        self.caption_expires_us = 0
        self.channel_ends: list[int] = []
        self.music = None
        self.music_expires_us = 0
        self.police = None
        self.keep_caption = False
        self.keep_music = False
        self.revision = 0

    def _changed(self):
        self.revision += 1

    def on_gap(self):
        """New epoch: keep text already on screen until it expires, drop police status."""
        self.keep_caption = self.caption_expires_us != 0
        self.keep_music = self.music_expires_us != 0
        if self.police is not None:
            self.police = None
            self._changed()

    def _set_caption(self, value, until_us, channel_ends=()):
        self.keep_caption = False
        self.caption_expires_us = until_us
        self.channel_ends = list(channel_ends)
        if value != self.caption:
            self.caption = value
            self._changed()

    def _clear_music(self):
        self.keep_music = False
        self.music_expires_us = 0
        if self.music is not None:
            self.music = None
            self._changed()

    # -- events --------------------------------------------------------------------
    @property
    def force_original(self) -> bool:
        return self.original_only >= {'radio', 'music', 'npc', 'police'}

    @force_original.setter
    def force_original(self, value: bool):
        self.original_only = {'radio', 'music', 'npc', 'police'} if value else set()

    def _strip(self, source_kind: str) -> bool:
        return LIBRARY_OF.get(source_kind, source_kind) in self.original_only

    def _localize(self, source_kind: str, text: str) -> str:
        """The translation as it should be shown: blank for original-only libraries, else converted."""
        library = LIBRARY_OF.get(source_kind, source_kind)
        if library in self.original_only:
            return ''
        if text and self.convert is not None and library in self.convert_libraries:
            return self.convert(text)
        return text

    def apply(self, event: dict):
        kind = event.get('event')
        now = clock_us()
        if kind == 'police':
            status = event.get('status') or {}
            if status:
                report = status.get('lastReport') or {}
                at = report.get('updatedAt')
                if not report.get('confirmed') or not isinstance(at, (int, float)) or at < 0 or at > now / 1e6:
                    return
            value = status or None
            if value != self.police:
                self.police = value
                self._changed()
        elif kind == 'music':
            music = event.get('music') or {}
            if self.keep_music and music.get('valid_until_us', 0) <= now:
                return
            self._set_music(music, now)
        elif kind == 'caption':
            self._apply_caption(event, now)

    def _set_music(self, song: dict, now: int):
        until = int(song.get('valid_until_us') or 0)
        current = song.get('current_index', -1)
        rows = song.get('cues') or []
        if not song.get('audio_id') or not song.get('title') or until <= now or current < -1 or len(rows) > 3:
            return self._clear_music()
        cues, found = [], current == -1
        for cue in rows:
            index, start, end = cue.get('index', -1), cue.get('start_seconds', -1), cue.get('end_seconds', -1)
            if index < 0 or start < 0 or end <= start:
                return self._clear_music()
            found |= index == current
            cues.append(dict(index=index, startSeconds=start, endSeconds=end,
                             original=cue.get('original', ''),
                             translation=self._localize('music', cue.get('translation', ''))))
        if not found:
            return self._clear_music()
        value = dict(visible=True, audioId=song['audio_id'], title=song['title'], artist=song.get('artist', ''),
                     instrumental=bool(song.get('instrumental')), currentIndex=current, cues=cues,
                     validUntilUs=until, positionSeconds=song.get('position_seconds', 0.0))
        self.keep_music = False
        self.music_expires_us = until
        if value != self.music:
            self.music = value
            self._changed()

    def _apply_caption(self, event: dict, now: int):
        if event.get('reason') in ('gap', 'stale_pcm'):
            self.keep_caption = self.caption_expires_us != 0
        original = event.get('source', '')
        translation = self._localize(event.get('source_kind', ''), event.get('translation', ''))
        until = int(event.get('valid_until_us') or 0)
        if not original and not translation:
            if not self.keep_caption:
                self._set_caption(None, 0)
            return
        kind = event.get('source_kind', '')
        channels, ends = [], []
        entries = event.get('channels') or []
        for ch in entries:
            end = int(ch.get('valid_until_us') or 0)
            src = ch.get('source_text', '')
            tr = self._localize(ch.get('source_kind', '') or event.get('source_kind', ''), ch.get('translated_text', ''))
            if end <= now or not (src or tr):
                continue
            ends.append(end)
            channels.append(dict(visible=True, original=src, translation=tr, source=ch.get('source_kind', ''),
                                 channel=ch.get('channel', ''), presentationId=ch.get('presentation_id', ''),
                                 speakerRole=ch.get('speaker_role', ch.get('speaker', '')),
                                 audioId=ch.get('audio_id', '')))
        if entries:
            if not channels:
                return
            until = max(ends)
        if until <= now:
            return
        if not channels and kind in ('police', 'music'):
            channels.append(dict(visible=True, source=kind, original=original, translation=translation,
                                 audioId=event.get('audio_id', ''),
                                 speakerRole=event.get('speaker_role', event.get('speaker', '')),
                                 presentationId=event.get('presentation_id', '')))
        self._set_caption(dict(visible=True, original=original, translation=translation,
                               source=KINDS.get(kind, ''), audioId=event.get('audio_id', ''), channels=channels),
                          until, ends)

    def expire(self):
        now = clock_us()
        if self.caption_expires_us and now >= self.caption_expires_us:
            self._set_caption(None, 0)
        elif self.caption and self.channel_ends:
            keep = [i for i, end in enumerate(self.channel_ends) if end > now]
            if len(keep) != len(self.channel_ends):
                channels = self.caption['channels']
                self.caption = dict(self.caption, channels=[channels[i] for i in keep])
                self.channel_ends = [self.channel_ends[i] for i in keep]
                self._changed()
        if self.music_expires_us and now >= self.music_expires_us:
            self._clear_music()

    # -- QML -----------------------------------------------------------------------
    def snapshot(self, pixel_ratio: float = 1.0) -> dict:
        s = self.settings
        lib = s.libraries
        return dict(
            active=True,
            customLayout=self.custom_layout,
            caption=self.caption,
            music=self.music,
            policeStatus=self.police,
            timeSeconds=clock_us() / 1e6,
            radioEnabled=lib.get('radio', True),
            npcEnabled=lib.get('npc', True),
            musicEnabled=lib.get('music', True),
            policeEnabled=lib.get('police', True),
            policeDisplayMode=s.police_display_mode,
            policePosition=s.police_position,
            policeRadioPosition=s.police_radio_position,
            policeStatusPosition=s.police_status_position,
            musicSize=s.music_size,
            musicPosition=s.music_position,
            displayMode=s.display_mode,
            lyricsDisplayMode=s.effective_lyrics_display_mode,   # read by the patched Hud.qml
            size=max(0, min(2, s.size)),   # the caption size itself comes from gsStyle (hud_style.py)
            # Upstream moves *bilingual* dialogue from "belowOfficial" up above the game's own subtitle
            # area. Our "Bottom" means the bottom in every mode: any other name gives the same lower
            # band without that move (GameSubCaption/PoliceChannelOverlay only test "top"/"aboveOfficial").
            position='bottom' if s.position == 'belowOfficial' else s.position,
            reducedMotion=s.reduced_motion,
            pixelRatio=pixel_ratio,
        )

    @property
    def has_police(self) -> bool:
        return self.police is not None
