"""Dialogue position "Right, under the lyrics": radio talk and NPC lines in a column below the lyrics."""
import json
import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest

from gamesub_overlay import demo, hud_patch, paths
from gamesub_overlay.config import Settings
from gamesub_overlay.hudstate import HudState

COLUMN = hud_patch.RIGHT_COLUMN


def test_default_and_old_settings_unchanged(tmp_path):
    assert Settings().position == 'belowOfficial'
    path = tmp_path / 'settings.json'
    path.write_text(json.dumps(dict(position='aboveOfficial', music_position='right')), 'utf-8')
    assert Settings.load(path).position == 'aboveOfficial'


def test_choice_round_trips(tmp_path):
    path = tmp_path / 'settings.json'
    Settings(position=COLUMN).save(path)
    assert Settings.load(path).position == COLUMN
    assert HudState(Settings(position=COLUMN)).snapshot()['position'] == COLUMN


def test_patches_add_the_column_only_to_the_dialogue_caption():
    layer, problems = hud_patch.patch_layer((paths.HUD_DIR / 'VideoOverlayLayer.qml').read_text('utf-8'))
    assert problems == []
    caption_block = layer[layer.index('GameSubCaption {'):layer.index('RadioLyricsOverlay {')]
    assert 'columnRect: root.dialogueColumn' in caption_block
    assert layer.count('columnRect:') == 1                    # lyrics and police are not moved
    caption, problems = hud_patch.patch_caption((paths.HUD_DIR / 'GameSubCaption.qml').read_text('utf-8'))
    assert problems == [] and 'if (inColumn) return columnRect' in caption


@pytest.fixture(scope='module')
def window():
    from PySide6.QtGui import QGuiApplication
    from gamesub_overlay import hud_i18n, overlay
    app = QGuiApplication.instance() or QGuiApplication([])
    win = overlay.HudWindow(hud_i18n.HudTranslator('zh-Hans'))
    assert win.patched and not win.patch_problem, win.warnings
    win.resize(3840, 2160)
    win.show()
    yield win
    win.close()
    del app


def _show(window, position, *kinds, music_position='right', display_mode=2):
    from PySide6.QtCore import QObject
    from PySide6.QtQuick import QQuickItem
    from PySide6.QtTest import QTest
    st = HudState(Settings(position=position, music_position=music_position, display_mode=display_mode,
                           libraries=dict(radio=True, music=True, npc=True, police=True)))
    for kind in kinds:
        sample = demo.sample_state(kind)
        st.music = sample.get('music', st.music)
        st.caption = sample.get('caption', st.caption)
    window.set_state(st.snapshot())
    QTest.qWait(50)
    root = window.rootObject()
    music = root.findChild(QObject, 'radioLyricsOverlay')
    caption, = [o for o in root.findChildren(QQuickItem)
                if o.metaObject().className().startswith('GameSubCaption_QMLTYPE')]
    return caption, music


def _rect(r):
    return r.x(), r.y(), r.width(), r.height()


def _bottom(r):
    return r.y() + r.height()


@pytest.mark.parametrize('kind', ['radio', 'npc'])
@pytest.mark.parametrize('position', ['belowOfficial', 'aboveOfficial', 'top'])
def test_other_positions_keep_the_centred_band(window, position, kind):
    caption, _ = _show(window, position, kind)
    x, y, w, h = _rect(caption.property('band'))
    assert caption.property('captionVisible') and not caption.property('inColumn')
    assert abs((x + w / 2) - 1920) < 2 and w > 3000             # centred, 80 % wide


def test_radio_talk_goes_under_the_lyrics(window):
    caption, music = _show(window, COLUMN, 'music', 'radio')
    assert music.property('hasLyrics') and caption.property('captionVisible')
    band, lyrics = caption.property('band'), music.property('lyricsBounds')
    assert caption.property('inColumn')
    assert band.y() >= _bottom(lyrics)                          # below, never over the lyrics
    assert abs((band.x() + band.width()) - (lyrics.x() + lyrics.width())) < 1   # same right edge
    assert _bottom(band) <= 2160 * .748 + 1                     # bottom of the screen stays free
    column_px = caption.property('fontPx')
    bottom_caption, _ = _show(window, 'belowOfficial', 'radio')   # the same item, now at the bottom
    assert column_px < bottom_caption.property('fontPx')        # a little smaller


@pytest.mark.parametrize('kind', ['radio', 'npc'])
def test_without_a_song_the_column_moves_up(window, kind):
    with_song, _ = _show(window, COLUMN, 'music', 'radio')
    y_with_song = with_song.property('band').y()
    caption, music = _show(window, COLUMN, kind)
    assert not music.property('hasContent') and caption.property('captionVisible')
    assert caption.property('band').y() < y_with_song
    assert abs(caption.property('band').y() - 2160 * .34) < 1


def test_lyrics_elsewhere_leave_the_right_column_at_its_top(window):
    caption, music = _show(window, COLUMN, 'music', 'radio', music_position='left')
    assert music.property('hasLyrics') and caption.property('captionVisible')
    assert abs(caption.property('band').y() - 2160 * .34) < 1
