# Song lyrics get their own text mode (2026-12-22)

Source: the owner asked for song lyrics in the original language only, while dialogue, radio talk,
pedestrians and police keep his chosen mode in Simplified Chinese.

## You will see

- **1a** "Song lyrics shown in the original language only, while dialogue keeps my mode with the translation."
- **1b** Done when: the tray menu, Subtitle display, has "Lyrics text" with Same as dialogue (default),
  Translation first, Bilingual, Original only; a choice applies at once, without a restart.
- **1c** Done when: an existing settings.json without the new key loads unchanged (lyrics follow the dialogue mode).

## What changed

- `config.py`: new setting `lyrics_display_mode` (-1 = same as dialogue, the default; 0 translation
  first, 1 original only, 2 bilingual) and `effective_lyrics_display_mode`. An unknown value follows the dialogue mode.
- `hudstate.py`: `hudState.lyricsDisplayMode` next to `displayMode`.
- `hud_patch.py`: the patched HUD copy passes `lyricsDisplayMode` to the lyrics panel (`RadioLyricsOverlay`)
  only. Dialogue, NPC and police still read `displayMode`. Upstream QML is not edited. `PATCH_VERSION` 6
  rebuilds the cached copy. If the patch stops matching a future upstream, the HUD falls back to the
  unpatched copy as before and the lyrics follow the dialogue mode.
- `app.py`: tray menu Subtitle display → Lyrics text. Disabled, like Text, when the lyrics have no translation
  in the subtitle language (they are original anyway).
- `translations/*/ui.csv`: "Lyrics text" and "Same as dialogue" in zh-Hans, zh-Hant and es (English is the key).

## Results

| # | Result | Local | Staging | Note |
|---|---|---|---|---|
| 1a | match | ![after](images/lyrics-text-lyrics-original-only.png) | | Lyrics: original only. Radio dialogue: bilingual, Chinese first. Before (Same as dialogue): ![before](images/lyrics-text-lyrics-same-as-dialogue.png) |
| 1b | match | ![menu](images/lyrics-text-menu-display.png) ![lyrics text](images/lyrics-text-menu-lyrics-text.png) | | The "after" picture of 1a was taken right after choosing 仅原文 in this menu, in the same running app, with no restart. |
| 1c | match | A settings file with only `display_mode: 2` and Simplified Chinese loaded with the menu on 与对白相同 and the lyrics bilingual; after the menu choice the file had `lyrics_display_mode: 1` and still `display_mode: 2`. | | |

How the pictures were made: the real app in demo mode (`OverlayApp(demo_mode=True)`), offscreen Qt,
1920x1080, interface and subtitles in Simplified Chinese, dialogue Bilingual; one song and one radio line
on screen together; the menu action was triggered programmatically. The overlay is transparent, so it was
drawn on a plain blue-grey backdrop instead of the game.

Not tested: the real game, and a live tray-menu click by hand (the action was triggered from code).
