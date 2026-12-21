"""Song lyrics have their own text mode (settings lyrics_display_mode); dialogue keeps display_mode."""
import json
import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest

from gamesub_overlay import demo, hud_patch, paths
from gamesub_overlay.config import Settings
from gamesub_overlay.hudstate import HudState

TRANSLATION_FIRST, ORIGINAL_ONLY, BILINGUAL, SAME = 0, 1, 2, -1


def test_default_follows_dialogue():
    s = Settings()
    assert s.lyrics_display_mode == SAME
    for mode in (TRANSLATION_FIRST, ORIGINAL_ONLY, BILINGUAL):
        s.display_mode = mode
        assert s.effective_lyrics_display_mode == mode


def test_old_settings_file_loads_unchanged(tmp_path):
    path = tmp_path / 'settings.json'
    path.write_text(json.dumps(dict(display_mode=BILINGUAL, subtitle_language='zh-Hans')), 'utf-8')
    s = Settings.load(path)
    assert (s.display_mode, s.lyrics_display_mode, s.effective_lyrics_display_mode) == (BILINGUAL, SAME, BILINGUAL)


def test_saved_choice_round_trips_and_bad_values_follow_dialogue(tmp_path):
    path = tmp_path / 'settings.json'
    Settings(display_mode=TRANSLATION_FIRST, lyrics_display_mode=ORIGINAL_ONLY).save(path)
    s = Settings.load(path)
    assert (s.display_mode, s.effective_lyrics_display_mode) == (TRANSLATION_FIRST, ORIGINAL_ONLY)
    assert Settings(display_mode=BILINGUAL, lyrics_display_mode=7).effective_lyrics_display_mode == BILINGUAL


def test_snapshot_carries_both_modes():
    snap = HudState(Settings(display_mode=BILINGUAL, lyrics_display_mode=ORIGINAL_ONLY)).snapshot()
    assert (snap['displayMode'], snap['lyricsDisplayMode']) == (BILINGUAL, ORIGINAL_ONLY)
    snap = HudState(Settings(display_mode=BILINGUAL)).snapshot()
    assert snap['lyricsDisplayMode'] == BILINGUAL


def test_patches_route_only_the_lyrics():
    hud, problems = hud_patch.patch_hud((paths.HUD_DIR / 'Hud.qml').read_text('utf-8'))
    assert problems == [] and 'root.state.lyricsDisplayMode' in hud
    layer, problems = hud_patch.patch_layer((paths.HUD_DIR / 'VideoOverlayLayer.qml').read_text('utf-8'))
    assert problems == []
    lyrics = layer[layer.index('RadioLyricsOverlay {'):]
    lyrics = lyrics[:lyrics.index('\n    }')]
    assert 'displayMode: root.gameSubLyricsDisplayMode' in lyrics
    dialogue = layer[layer.index('GameSubCaption {'):layer.index('RadioLyricsOverlay {')]
    assert 'displayMode: root.gameSubDisplayMode' in dialogue           # dialogue unchanged
    assert layer.count('gameSubLyricsDisplayMode') == 2                 # the property and the lyrics only


@pytest.fixture(scope='module')
def window():
    from PySide6.QtGui import QGuiApplication
    from gamesub_overlay import hud_i18n, overlay
    app = QGuiApplication.instance() or QGuiApplication([])
    win = overlay.HudWindow(hud_i18n.HudTranslator('zh-Hans'))
    assert win.patched and not win.patch_problem, win.warnings
    win.resize(1920, 1080)
    yield win
    win.close()
    del app


# Demo content: lyric cue 1 is 'We keep moving along the coast' / '我们沿着海岸一直向前'.
EN_LYRIC, ZH_LYRIC = 'We keep moving along the coast', '我们沿着海岸一直向前'


@pytest.mark.parametrize('dialogue, lyrics, lyric_primary, dialogue_secondary_shown', [
    (BILINGUAL, SAME, ZH_LYRIC, True),
    (BILINGUAL, ORIGINAL_ONLY, EN_LYRIC, True),           # the owner's case
    (TRANSLATION_FIRST, ORIGINAL_ONLY, EN_LYRIC, False),
    (ORIGINAL_ONLY, TRANSLATION_FIRST, ZH_LYRIC, False),
    (TRANSLATION_FIRST, BILINGUAL, ZH_LYRIC, False),
])
def test_rendered_text_per_mode(window, dialogue, lyrics, lyric_primary, dialogue_secondary_shown):
    from PySide6.QtCore import QObject
    from PySide6.QtTest import QTest
    st = HudState(Settings(display_mode=dialogue, lyrics_display_mode=lyrics,
                           libraries=dict(radio=True, music=True, npc=True, police=True)))
    st.music = demo.sample_state('music')['music']
    st.caption = demo.sample_state('radio')['caption']
    window.set_state(st.snapshot())
    QTest.qWait(50)
    root = window.rootObject()
    music = root.findChild(QObject, 'radioLyricsOverlay')
    assert music.property('displayMode') == (dialogue if lyrics == SAME else lyrics)
    assert music.property('currentText') == lyric_primary
    assert music.property('sideBilingual') == (lyrics == BILINGUAL or (lyrics == SAME and dialogue == BILINGUAL))
    from PySide6.QtQuick import QQuickItem
    caption, = [o for o in root.findChildren(QQuickItem)
                if o.metaObject().className().startswith('GameSubCaption_QMLTYPE')]
    assert caption.property('displayMode') == dialogue
    zh_line = demo.sample_state('radio')['caption']['translation']
    assert caption.property('primary') == (zh_line if dialogue != ORIGINAL_ONLY else
                                           demo.sample_state('radio')['caption']['original'])
    assert bool(caption.property('secondary')) == dialogue_secondary_shown
