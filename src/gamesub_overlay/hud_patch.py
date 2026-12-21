"""Build a translatable copy of the upstream HUD QML without editing upstream/.

The copy lives in %LOCALAPPDATA%\\GameSubOverlay\\hud\\<hash>\\ (hash of the upstream QML and of
PATCH_VERSION) and differs from upstream only in display code:

  * PoliceChannelOverlay.qml: every `text:` binding of the status card is wrapped in
    gsTr.t(...), except the subtitle lines (they already follow the subtitle language);
    width reservations measured on Chinese sample text use the translated text
  * GameSubCaption.qml: the 电台：/播客：/路人： prefixes go through gsTr.t
  * Hud.qml / VideoOverlayLayer.qml: song lyrics read their own text mode (lyricsDisplayMode)
  * VideoOverlayLayer.qml / GameSubCaption.qml: Dialogue position "Right, under the lyrics"
  * font paths point back to upstream/hud/fonts, so the 33 MB of fonts are not copied

Logic that compares Chinese values (unit === "路障" ...) is left alone. If upstream changes so
that a rule no longer matches, the unpatched HUD is used (Chinese labels) and the reason is
returned, instead of risking a broken overlay.
"""

import hashlib
import os
from pathlib import Path
import re
import shutil

from PySide6.QtCore import QUrl

from . import paths

PATCH_VERSION = 7
CJK = re.compile(r'[㐀-鿿]')
# `text:` bindings that show subtitles, not card labels (matched on their expression).
SUBTITLE_BINDINGS = ('ticker.', 'plate.singleLine(', 'plate.presented')
CONTINUES = ('?', ':', '||', '&&', '+', '.', ')')


def cache_root() -> Path:
    base = os.environ.get('LOCALAPPDATA') or str(Path.home() / 'AppData' / 'Local')
    return Path(base) / 'GameSubOverlay' / 'hud'


def _balanced(text: str) -> bool:
    depth = 0
    quote = None
    for ch in text:
        if quote:
            if ch == quote:
                quote = None
        elif ch in '"\'':
            quote = ch
        elif ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth -= 1
    return depth <= 0


def wrap_text_bindings(source: str) -> tuple[str, int]:
    lines = source.split('\n')
    out, i, wrapped = [], 0, 0
    binding = re.compile(r'^(\s*)text:\s*(.*)$')
    while i < len(lines):
        m = binding.match(lines[i])
        if not m:
            out.append(lines[i])
            i += 1
            continue
        indent, expr = m.groups()
        # Collect the whole binding expression.
        j = i
        if expr.strip() == '{':
            depth, j = 1, i + 1
            while j < len(lines) and depth > 0:
                depth += lines[j].count('{') - lines[j].count('}')
                j += 1
            j -= 1
        else:
            while j + 1 < len(lines):
                joined = '\n'.join([expr] + [lines[k] for k in range(i + 1, j + 1)])
                nxt = lines[j + 1].strip()
                if not _balanced(joined) or joined.rstrip().endswith(('?', ':', '||', '&&', '+', '(', ',')) \
                        or nxt.startswith(CONTINUES):
                    j += 1
                else:
                    break
        block = [expr] + lines[i + 1:j + 1]
        whole = '\n'.join(block)
        if any(marker in whole for marker in SUBTITLE_BINDINGS):
            out.extend(lines[i:j + 1])
        elif expr.strip() == '{':
            out.append(f'{indent}text: gsTr.t((function() {{')
            out.extend(lines[i + 1:j])
            out.append(lines[j].rstrip()[:-1] + '})())')   # the closing brace of the block
            wrapped += 1
        else:
            block[0] = f'{indent}text: gsTr.t({expr}'
            block[-1] = block[-1].rstrip() + ')'
            out.extend(block)
            wrapped += 1
        i = j + 1
    return '\n'.join(out), wrapped


# Width measurements of subtitle lines stay as they are (those lines are not translated here).
SUBTITLE_MEASURE = re.compile(r'\bline\b|singleLine|sourceText|value\.text')
LABEL_COLUMN = 'readonly property int labelColumnWidth: 60'
# Labels shown in the fixed-width label column of the police card.
COLUMN_LABELS = ('载具', '移动', '已知位置', '警力部署点')


def wrap_measures(source: str) -> tuple[str, int]:
    """advanceWidth(x) -> advanceWidth(gsTr.t(x)), so the card is sized for the translated text."""
    out, pos, count = [], 0, 0
    key = 'advanceWidth('
    while True:
        i = source.find(key, pos)
        if i < 0:
            break
        start = i + len(key)
        depth, j = 1, start
        while j < len(source) and depth:
            depth += {'(': 1, ')': -1}.get(source[j], 0)
            j += 1
        arg = source[start:j - 1]
        out.append(source[pos:start])
        if arg.startswith('gsTr.t(') or SUBTITLE_MEASURE.search(arg):
            out.append(arg)
        else:
            out.append(f'gsTr.t({arg})')
            count += 1
        out.append(')')
        pos = j
    out.append(source[pos:])
    return ''.join(out), count


# Police radio lines follow the caption colour (light colours only) and size.
POLICE_STYLE = (
    (r'(textObjectName: "policeCaptionPrimaryLine"\s*\n\s*color: )root\.cInkPrimary',
     r'\1(gsStyle.plateColor || root.cInkPrimary)'),
    (r'(textObjectName: "policeCaptionSourceLine"\s*\n\s*color: )root\.cSourceText',
     r'\1(gsStyle.plateSecondaryColor || root.cSourceText)'),
    (r'readonly property int pxCaption: 16', 'readonly property real pxCaption: Math.round(16*gsStyle.scale)'),
    (r'readonly property int pxSource: 14', 'readonly property real pxSource: Math.round(14*gsStyle.scale)'),
)
# Lyrics follow the caption colour and size.
LYRICS_STYLE = (
    (r'color:line\.current \? "#FAFAFA" : "#E5E5E5"(\s*\n\s*)style:Text\.Outline; styleColor:"#141418"',
     r'color:line.current ? gsStyle.primaryColor : gsStyle.secondaryColor\1style:Text.Outline; styleColor:gsStyle.outlineColor'),
    (r'font\.weight:Font\.Normal; color:"#E5E5E5"; style:Text\.Outline; styleColor:"#141418"',
     'font.weight:Font.Normal; color:gsStyle.secondaryColor; style:Text.Outline; styleColor:gsStyle.outlineColor'),
    (r'(\[\d+,\d+,\d+\]\[Math\.max\(0,Math\.min\(2,sizePreset\)\)\])', r'(\1*gsStyle.scale)'),
)


def _apply(source: str, rules, name: str, counts=None) -> tuple[str, list[str]]:
    problems = []
    for i, (pattern, repl) in enumerate(rules):
        source, n = re.subn(pattern, repl, source)
        want = (counts or {}).get(i, 1)
        if n != want:
            problems.append(f'{name} style rule {i}: {n} matches, expected {want}')
    return source, problems


def patch_lyrics(source: str) -> tuple[str, list[str]]:
    return _apply(source, LYRICS_STYLE, 'lyrics', {2: 3})


def patch_police(source: str) -> tuple[str, list[str]]:
    source, problems = _apply(source, POLICE_STYLE, 'police')
    source, n = wrap_text_bindings(source)
    if n < 15:
        problems.append(f'only {n} police card text bindings found')
    source, n = wrap_measures(source)
    if n < 10:
        problems.append(f'only {n} width measurements found')
    if source.count(LABEL_COLUMN) != 1:
        problems.append('label column width not found')
    widths = ', '.join(f'metaMetrics.advanceWidth(gsTr.t("{label}"))' for label in COLUMN_LABELS)
    source = source.replace(LABEL_COLUMN, 'readonly property int labelColumnWidth: '
                            f'Math.max(60, Math.ceil(Math.max({widths})) + 8)')
    return source, problems


# Dialogue position "Right, under the lyrics": caption size relative to the bottom band.
COLUMN_SCALE = .85
# Caption style (hud_style.CaptionStyle, context property gsStyle): text colours and size table.
CAPTION_STYLE = (
    ('color: "#FAFAFA"', 'color: gsStyle.primaryColor', 1),
    ('color: "#E5E5E5"', 'color: gsStyle.secondaryColor', 1),
    ('styleColor: "#141418"', 'styleColor: gsStyle.outlineColor', 2),
    # A caption in the side column (columnRect, below) is a little smaller than at the bottom.
    ('[24,27,32][Math.max(0,Math.min(2,sizePreset))]', f'gsStyle.basePx*(inColumn ? {COLUMN_SCALE} : 1)', 1),
    # The side column: its band is given by the layer, its text sits at the top and is right-aligned
    # (like the lyrics above it).
    ('    property rect topObstacle: Qt.rect(0, 0, 0, 0)\n',
     '    property rect topObstacle: Qt.rect(0, 0, 0, 0)\n'
     '    property rect columnRect: Qt.rect(0, 0, 0, 0)\n'
     '    readonly property bool inColumn: !placement && columnRect.width > 0\n', 1),
    ('if (layoutData != null) return layoutData.captionRect',
     'if (inColumn) return columnRect\n        if (layoutData != null) return layoutData.captionRect', 1),
    ('root.position === "top" ? 2 :', 'root.position === "top" || root.inColumn ? 2 :', 1),
    ('horizontalAlignment: Text.AlignHCenter', 'horizontalAlignment: root.inColumn ? Text.AlignRight : Text.AlignHCenter', 2),
    # The bottom band starts at a fixed 87.2% of the picture, which squeezes bilingual or larger
    # text. Let it grow upwards to fit the chosen size (the text stays anchored to the bottom).
    ('r.y+r.height*.872',
     'Math.min(r.y+r.height*.872, bottom-(9+(2+(secondary.length > 0 ? .8 : 0))*lineRatio'
     '*gsStyle.basePx*Math.min(r.width/1920,r.height/1080)))', 1),
)


def _replace(source: str, rules, name: str) -> tuple[str, list[str]]:
    problems = []
    for old, new, count in rules:
        if source.count(old) != count:
            problems.append(f'{name} {old.strip()[:60]!r} found {source.count(old)} times, expected {count}')
        source = source.replace(old, new)
    return source, problems


def patch_caption(source: str) -> tuple[str, list[str]]:
    source, problems = _replace(source, CAPTION_STYLE, 'caption style')
    for label in ('"电台："', '"播客："', '"路人："'):
        if source.count(label) != 1:
            problems.append(f'caption prefix {label} not found once')
        source = source.replace(label, f'gsTr.t({label})')
    return source, problems


# Song lyrics get their own text mode (hudState.lyricsDisplayMode, settings lyrics_display_mode);
# dialogue, NPC and police keep displayMode. Without the key the lyrics follow displayMode.
HUD_LYRICS_MODE = (
    (r'(\n(\s*)gameSubDisplayMode: Number\(root\.state\.displayMode \|\| 0\)\n)',
     r'\1\2gameSubLyricsDisplayMode: Number(root.state.lyricsDisplayMode ?? root.state.displayMode ?? 0)\n'),
)
LAYER_LYRICS_MODE = (
    (r'(\n(\s*)property int gameSubDisplayMode: 0\n)',
     r'\1\2property int gameSubLyricsDisplayMode: gameSubDisplayMode\n'),
    (r'(RadioLyricsOverlay \{[^}]*?displayMode: root\.)gameSubDisplayMode\b', r'\1gameSubLyricsDisplayMode'),
)


def patch_hud(source: str) -> tuple[str, list[str]]:
    return _apply(source, HUD_LYRICS_MODE, 'Hud lyrics mode')


# Dialogue position "Right, under the lyrics" (settings position = RIGHT_COLUMN): radio talk and NPC
# lines go to a column on the right, stacked below the lyrics panel and the song title when they are on
# the right too, else starting where the lyrics would start. The bottom stays free for the game's own
# subtitles. Same 1920x1080 design canvas and side bottom limit (74.8%) as the lyrics.
RIGHT_COLUMN = 'rightUnderLyrics'
# The column's band, in screen pixels (same formulas as the lyrics' 1920x1080 design canvas).
DIALOGUE_COLUMN = """    readonly property rect dialogueColumn: {
        const r = videoRect, s = Math.max(0, Math.min(r.width/1920, r.height/1080))
        if (gameSubPosition !== "%s" || s <= 0) return Qt.rect(0, 0, 0, 0)
        const left = r.x + (r.width-1920*s)/2, top = r.y + (r.height-1080*s)/2
        const w = 460*s, x = left + 1920*.985*s - w
        let y = top + 1080*.34*s
        if (music.hasContent && music.position === "right") {
            const l = music.hasLyrics ? music.lyricsBounds : Qt.rect(0, 0, 0, 0), m = music.metadataBounds
            const below = Math.max(l.height > 0 ? l.y+l.height : 0, m.height > 0 ? m.y+m.height : 0)
            if (below > 0) y = below + 16*s
        }
        const bottom = Math.min(top + 1080*.748*s, height - bottomInset)
        return Qt.rect(x, y, w, Math.max(0, bottom-y))
    }
""" % RIGHT_COLUMN
LAYER_COLUMN = (
    ('\n    GameSubCaption {\n', '\n' + DIALOGUE_COLUMN + '    GameSubCaption {\n', 1),
    ('        topObstacle: police.statusBounds\n    }\n    RadioLyricsOverlay {',
     '        topObstacle: police.statusBounds\n        columnRect: root.dialogueColumn\n    }\n'
     '    RadioLyricsOverlay {', 1),
)


def patch_layer(source: str) -> tuple[str, list[str]]:
    source, problems = _apply(source, LAYER_LYRICS_MODE, 'layer lyrics mode')
    source, more = _replace(source, LAYER_COLUMN, 'layer dialogue column')
    return source, problems + more


PATCHES = {'PoliceChannelOverlay.qml': patch_police, 'GameSubCaption.qml': patch_caption,
           'RadioLyricsOverlay.qml': patch_lyrics, 'Hud.qml': patch_hud, 'VideoOverlayLayer.qml': patch_layer}


def _fonts(source: str) -> str:
    url = QUrl.fromLocalFile(str(paths.HUD_DIR / 'fonts')).toString()
    return re.sub(r'(source:\s*")fonts/', lambda m: m.group(1) + url + '/', source)


def patched_hud() -> tuple[Path | None, str]:
    """(path of the patched Hud.qml, '') or (None, reason) when the upstream QML cannot be patched."""
    qml_files = sorted(paths.HUD_DIR.glob('*.qml'))
    digest = hashlib.sha1(f'v{PATCH_VERSION}|{paths.HUD_DIR}'.encode())
    for f in qml_files:
        digest.update(f.name.encode())
        digest.update(f.read_bytes())
    target = cache_root() / digest.hexdigest()[:16]
    if (target / 'Hud.qml').is_file():
        return target / 'Hud.qml', ''
    problems = []
    texts = {}
    for f in qml_files:
        text = f.read_text('utf-8')
        if f.name in PATCHES:
            text, found = PATCHES[f.name](text)
            problems += [f'{f.name}: {p}' for p in found]
        texts[f.name] = _fonts(text)
    missing = set(PATCHES) - set(texts)
    if missing:
        problems.append('missing ' + ', '.join(sorted(missing)))
    if problems:
        return None, '; '.join(problems)
    tmp = target.with_name(target.name + '.tmp')
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for name, text in texts.items():
        (tmp / name).write_text(text, 'utf-8')
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    tmp.replace(target)
    for old in cache_root().iterdir():      # keep only the current version
        if old != target and old.is_dir():
            shutil.rmtree(old, ignore_errors=True)
    return target / 'Hud.qml', ''
