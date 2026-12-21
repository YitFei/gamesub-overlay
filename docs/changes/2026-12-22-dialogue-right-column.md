# Dialogue position: "Right, under the lyrics" (2026-12-22)

Source: the owner keeps the lyrics on the right and the police card top left. Radio talk and
pedestrian (NPC) lines were drawn at the bottom, next to the game's own story subtitles. The owner
wants them in a column on the right, under the lyrics, so the bottom belongs to the game's subtitles.

## Routing today (checked in the code)

GameSub has no story dialogue of its own: story subtitles are drawn by the game. "Dialogue position"
(`position` in settings.json) is read by one caption block only (`GameSubCaption`, fed by
`entertainmentCaption` in `upstream/hud/VideoOverlayLayer.qml`), which shows:

| Source (`hudstate.KINDS` / `LIBRARY_OF`) | Drawn by | Position setting |
|---|---|---|
| radio, podcast talk | dialogue caption | Dialogue position |
| npc (pedestrians) | dialogue caption | Dialogue position |
| music (song lyrics) | lyrics panel | Lyrics position |
| police radio lines and status card | police overlay | Police radio position / status card (police only checks whether Dialogue position is Top) |

Upstream rule kept as it is: an NPC line is hidden while a song or radio talk is on screen, so an NPC
line and lyrics never show together. That is why the proof shows the radio line, not an NPC line, under
the lyrics.

So no separate menu was needed: the new choice is one more value of Dialogue position.

## You will see

- **1a** "With Dialogue position = Right, under the lyrics, radio talk shows on the right below the
  song lyrics, and the bottom of the screen is free for the game's subtitles."
- **1b** "With no song playing, radio talk and pedestrian lines move up to where the lyrics would start."
- **1c** Done when: the other positions (Bottom, Above the bottom, Top) and the default look exactly as before.
- **1d** Done when: the tray menu Subtitle display > Dialogue position lists "Right, under the lyrics"
  (右侧，歌词下方 / 右側，歌詞下方 / A la derecha, bajo la letra); a choice applies at once.

## What changed

- `hud_patch.py` (`PATCH_VERSION` 7): the patched `VideoOverlayLayer.qml` computes `dialogueColumn`
  when the position is `rightUnderLyrics`: right edge aligned with the lyrics panel, 460 px wide on the
  1920x1080 design canvas, starting 16 px below the lyrics panel and song title when the lyrics are on
  the right (else at 34% height, where the lyrics would start), ending at 74.8% height (the lyrics'
  own bottom limit). The patched `GameSubCaption.qml` uses that band, puts the text at its top,
  right-aligns it, and sizes it at 85% of the chosen caption size. Colour and size presets still apply.
  A custom layout file still wins. If the patch stops matching a future upstream, the unpatched HUD is
  used and this choice shows at the bottom.
- `app.py`: the menu entry. `config.py`: the value is documented; the default stays `belowOfficial`.
- `translations/*/ui.csv`: the label in zh-Hans, zh-Hant and es.
- `tests/test_dialogue_column.py`: default and old settings load unchanged, the choice round-trips,
  only the dialogue caption gets the column, and rendered geometry per position at 3840x2160.

## Results

| # | Result | Local | Note |
|---|---|---|---|
| 1a | match | ![a](images/dialogue-right-a-right-song-radio.png) | Song lyrics right, radio line under them, police card top left, bottom free. |
| 1b | match | ![radio](images/dialogue-right-b-right-no-song-radio.png) ![npc](images/dialogue-right-b-right-no-song-npc.png) | No song: radio line, then a pedestrian line, at the top of the column. |
| 1c | match | ![today](images/dialogue-right-c-owner-today.png) ![default](images/dialogue-right-c-default-bottom.png) | Above the bottom (the owner's setting today) and Bottom (default), rendered on this branch and on main: identical except the animated equaliser bars beside the song title (x 3532-3572, y 612-628). |
| 1d | match (tests) | | Menu entry and translations checked by `scripts/update_ui_strings.py --check` (OK); live apply is the same `set_display` path as the other positions. The tray menu was not clicked by hand. |

How the pictures were made: the HUD window (the same patched QML the app loads) offscreen at
3840x2160, demo sample content (`demo.sample_state`), subtitles Simplified Chinese, bilingual, lyrics
right; drawn on a plain backdrop with a dashed box marking where the game's own subtitles appear.

Not tested: the real game, and a tray-menu click by hand.
