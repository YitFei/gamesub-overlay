"""User settings, stored as JSON in %APPDATA%\\GameSubOverlay\\settings.json."""

from dataclasses import asdict, dataclass, field, fields
import json
import os
from pathlib import Path

MONITOR = '<monitor>'
# Executables of the GTA VI PC builds the overlay follows automatically (fnmatch, case-insensitive).
GAME_PROCESSES = ('victory*.exe', 'larp*.exe', 'gta6*.exe', 'gtavi*.exe', 'game_scarlett*.exe')

LIBRARIES = ('radio', 'music', 'npc', 'police')
# Resource ids in the upstream manifest that belong to each user-facing library.
LIBRARY_RESOURCES = {
    'radio': ('radio',),
    'music': ('music',),
    'npc': ('npc',),
    'police': ('police_unified', 'police', 'police_dispatch', 'police_officers', 'police_radio_supplement'),
}


def settings_dir() -> Path:
    base = os.environ.get('APPDATA') or str(Path.home())
    return Path(base) / 'GameSubOverlay'


@dataclass
class Settings:
    # GameSub resource folder containing resources.json (prepared database)
    data_dir: str = ''
    ui_language: str = ''        # '' = follow the Windows display language
    subtitle_language: str = ''  # '' = same as the interface language
    # Recognition libraries. Defaults keep CPU low: radio + music only (see docs/BENCHMARK.md).
    libraries: dict = field(default_factory=lambda: dict(radio=True, music=True, npc=False, police=False))
    police_fast_scan: bool = False
    npc_mode: int = 1            # 1 = completion, 0 = precision (same as Veyra)
    offset_ms: int = 0           # positive shows captions earlier
    # Audio input: None = default output device loopback; otherwise PyAudioWPatch device index
    device: int | None = None
    record_dir: str = ''         # where "record while testing" writes WAV files
    # Overlay placement
    # Overlay target: '' = auto (follow a window matching game_processes, else the monitor),
    # MONITOR = always cover the monitor, anything else = follow that exe name.
    target_process: str = ''
    game_processes: list = field(default_factory=lambda: list(GAME_PROCESSES))
    monitor: int = 0             # monitor index used when no game window is followed
    fit_16x9: bool = True        # keep the HUD inside the centred 16:9 game picture
    # HUD appearance (same meanings and value ranges as Veyra's GameSub preferences)
    display_mode: int = 0        # 0 Chinese first, 1 original only, 2 bilingual
    lyrics_display_mode: int = -1    # song lyrics: -1 same as display_mode, else 0/1/2 as above
    size: int = 1                # -1 extra small, 0 small, 1 medium, 2 large, 3 extra large
    caption_color: str = ''      # '' white, black/pink/blue/yellow or #RRGGBB
    # Dialogue position (radio/podcast talk and NPC lines): belowOfficial | aboveOfficial | top |
    # rightUnderLyrics (a column on the right, below the lyrics). Unknown values show at the bottom.
    position: str = 'belowOfficial'
    music_position: str = 'right'    # right | left | top | bottom
    music_size: int = 1
    police_display_mode: int = 1     # 0 hides the police status card
    police_position: str = 'topLeft'
    police_radio_position: str = 'topLeft'  # topLeft | bottomRight | aboveMinimap | belowWanted
    police_status_position: str = 'topLeft'
    reduced_motion: bool = False
    custom_layout: str = ''      # path to a hud-layout.json exported by the layout editor
    # Updates: only a notification with a link to the release page, never an automatic download.
    check_updates: bool = True
    last_update_check: float = 0.0

    @classmethod
    def load(cls, path: Path | None = None) -> 'Settings':
        path = path or settings_dir() / 'settings.json'
        try:
            raw = json.loads(path.read_text('utf-8'))
        except (OSError, ValueError):
            return cls()
        known = {f.name for f in fields(cls)}
        value = cls(**{k: v for k, v in raw.items() if k in known})
        value.libraries = {**cls().libraries, **{k: bool(v) for k, v in dict(value.libraries).items() if k in LIBRARIES}}
        return value

    @property
    def effective_lyrics_display_mode(self) -> int:
        """The text mode the song lyrics use: their own choice, or the dialogue mode."""
        return self.lyrics_display_mode if self.lyrics_display_mode in (0, 1, 2) else self.display_mode

    def save(self, path: Path | None = None) -> None:
        path = path or settings_dir() / 'settings.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2) + '\n', 'utf-8')
        os.replace(tmp, path)

    def manifest(self) -> Path:
        return Path(self.data_dir) / 'resources.json'


def write_enabled_manifest(settings: Settings, subtitle_pack: dict | None = None) -> Path:
    """Write a copy of the upstream manifest with only the chosen libraries enabled.

    It sits next to the original so relative paths keep working. When a community
    subtitle pack is given, its databases replace the upstream subtitles of the
    libraries it covers (see languagepacks.py).
    """
    source = settings.manifest()
    doc = json.loads(source.read_text('utf-8'))
    enabled_ids = {rid for lib, on in settings.libraries.items() if on for rid in LIBRARY_RESOURCES[lib]}
    by_resource = {entry['resource_id']: entry for entry in (subtitle_pack or {}).values()}
    for row in doc.get('resources', []):
        row['enabled'] = row.get('id') in enabled_ids and row.get('enabled', True)
        entry = by_resource.get(row.get('id'))
        if entry is not None:
            row['subtitles'] = Path(os.path.relpath(entry['path'], source.parent)).as_posix()
    target = source.with_name('.overlay-resources.json')
    text = json.dumps(doc, ensure_ascii=False, indent=2) + '\n'
    try:
        if target.read_text('utf-8') == text:
            return target
    except OSError:
        pass
    tmp = target.with_suffix('.tmp')
    tmp.write_text(text, 'utf-8')
    os.replace(tmp, target)
    return target


def any_library_enabled(settings: Settings) -> bool:
    return any(settings.libraries.get(k) for k in LIBRARIES)
