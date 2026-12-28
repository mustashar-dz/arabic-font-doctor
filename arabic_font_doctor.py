"""Check whether a font is safe for Arabic text.

    arabic-font-doctor Cairo.ttf ReemKufi.woff2
    arabic-font-doctor fonts/*.ttf --json

It shapes each letter with HarfBuzz, the engine browsers use, draws it, and looks at the ink.
A character table can say that a letter exists; only the drawing shows that its dot is gone.

Exit code: 0 when no font has an error, 1 when one has, 2 when a file cannot be read.
"""
import argparse
import io
import json
import sys

import numpy as np
import uharfbuzz as hb
from fontTools.ttLib import TTFont, TTLibError

__version__ = '1.0.0'

ZWJ = '\u200d'
LETTERS = 'ءآأؤإئابةتثجحخدذرزسشصضطظعغفقكلمنهوىي'
MARKS = '\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652'
COVERAGE = [
    # group, characters, level when some are missing
    ('Arabic letters', LETTERS, 'error'),
    ('Arabic punctuation', '،؛؟', 'error'),
    ('Tatweel', 'ـ', 'warning'),
    ('Vowel marks', MARKS, 'warning'),
    ('Arabic-Indic digits', '٠١٢٣٤٥٦٧٨٩٪', 'warning'),
    ('Latin digits and signs', '0123456789%.,:/()-+', 'warning'),
    ('Quotes, dashes, ellipsis', '«»–—…', 'warning'),
    ('Latin letters', 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz', 'info'),
    ('Persian and Urdu letters', 'پچژکگیٹڈڑںھہے', 'info'),
]
# Letters that differ by their dots alone. In each group, no two may look the same in the positions listed.
# Final and isolated ف ق ن ي have bodies of their own.
_ALL = ('isolated', 'initial', 'medial', 'final')
_JOINED = ('initial', 'medial')
_ENDS = ('isolated', 'final')
DOT_GROUPS = [
    ('حجخ', _ALL), ('دذ', _ENDS), ('رز', _ENDS), ('سش', _ALL), ('صض', _ALL), ('طظ', _ALL), ('عغ', _ALL),
    ('بتث', _ENDS), ('بتثني', _JOINED), ('فق', _ALL), ('هة', _ENDS),
]
# A dotted letter, its twin without dots: used to see whether the dot stays clear of a tall letter before it.
BESIDE_LAM = ['خح', 'غع', 'ضص', 'شس', 'ظط']
_CONTEXT = {'isolated': ('', ''), 'initial': ('', ZWJ), 'medial': (ZWJ, ZWJ), 'final': (ZWJ, '')}
_SIZE = 160  # pixels per em
_CLOSE = 3  # ink grown by this many pixels on each side closes gaps under 0.0375 em, about one pixel at 30 px


class Pen:
    """Collects the outline of a glyph as line segments."""

    def __init__(self):
        self.segments = []
        self.start = self.at = (0, 0)

    def move_to(self, x, y, *_):
        self.start = self.at = (x, y)

    def line_to(self, x, y, *_):
        self.segments.append((*self.at, x, y))
        self.at = (x, y)

    def quadratic_to(self, cx, cy, x, y, *_):
        x0, y0 = self.at
        for i in range(1, 9):
            t = i / 8
            u = 1 - t
            self.line_to(u * u * x0 + 2 * u * t * cx + t * t * x, u * u * y0 + 2 * u * t * cy + t * t * y)

    def cubic_to(self, ax, ay, bx, by, x, y, *_):
        x0, y0 = self.at
        for i in range(1, 13):
            t = i / 12
            u = 1 - t
            self.line_to(u ** 3 * x0 + 3 * u * u * t * ax + 3 * u * t * t * bx + t ** 3 * x,
                         u ** 3 * y0 + 3 * u * u * t * ay + 3 * u * t * t * by + t ** 3 * y)

    def close_path(self, *_):
        if self.at != self.start:
            self.line_to(*self.start)


class Shaper:
    def __init__(self, data):
        self.face = hb.Face(data)
        self.font = hb.Font(self.face)
        self.upem = self.face.upem
        self._outlines = {}
        self.funcs = hb.DrawFuncs()
        self.funcs.set_move_to_func(lambda x, y, pen: pen.move_to(x, y))
        self.funcs.set_line_to_func(lambda x, y, pen: pen.line_to(x, y))
        self.funcs.set_quadratic_to_func(lambda cx, cy, x, y, pen: pen.quadratic_to(cx, cy, x, y))
        self.funcs.set_cubic_to_func(lambda ax, ay, bx, by, x, y, pen: pen.cubic_to(ax, ay, bx, by, x, y))
        self.funcs.set_close_path_func(lambda pen: pen.close_path())

    def set_weight(self, weight):
        self.font.set_variations({'wght': weight})
        self._outlines.clear()

    def shape(self, text):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.direction, buf.script, buf.language = 'rtl', 'Arab', 'ar'
        hb.shape(self.font, buf)
        return list(zip(buf.glyph_infos, buf.glyph_positions))

    def _outline(self, gid):
        if gid not in self._outlines:
            pen = Pen()
            self.font.draw_glyph(gid, self.funcs, pen)
            self._outlines[gid] = np.array(pen.segments, dtype=float).reshape(-1, 4)
        return self._outlines[gid]

    def draw(self, text):
        """Black and white picture of the text, cropped to its ink."""
        parts, x, y = [], 0, 0
        for info, pos in self.shape(text):
            seg = self._outline(info.codepoint)
            if len(seg):
                dx, dy = x + pos.x_offset, y + pos.y_offset
                parts.append(seg + (dx, dy, dx, dy))
            x += pos.x_advance
            y += pos.y_advance
        if not parts:
            return np.zeros((0, 0), bool)
        return rasterize(np.concatenate(parts) * (_SIZE / self.upem))


def rasterize(seg):
    """Fills segments with the nonzero rule, so overlapping contours stay solid."""
    x0, y0 = np.floor(seg[:, 0::2].min()) - 1, np.floor(seg[:, 1::2].min()) - 1
    w = int(np.ceil(seg[:, 0::2].max()) - x0) + 2
    h = int(np.ceil(seg[:, 1::2].max()) - y0) + 2
    winding = np.zeros((h, w + 1), int)
    for ax, ay, bx, by in seg - (x0, y0, x0, y0):
        if ay == by:
            continue
        step = 1 if by > ay else -1
        lo, hi = sorted((ay, by))
        rows = np.arange(int(np.ceil(lo - 0.5)), int(np.ceil(hi - 0.5)))  # pixel centres between the two ends
        xs = ax + (rows + 0.5 - ay) * (bx - ax) / (by - ay)
        np.add.at(winding, (rows, np.clip(np.ceil(xs - 0.5).astype(int), 0, w)), step)
    ink = np.cumsum(winding, axis=1)[:, :w] != 0
    if not ink.any():
        return np.zeros((0, 0), bool)
    rows, cols = np.flatnonzero(ink.any(1)), np.flatnonzero(ink.any(0))
    return ink[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1][::-1]


def same_ink(a, b):
    """True when two pictures match to within the noise of rounding."""
    if a.size == 0 or b.size == 0:
        return a.size == b.size
    if abs(a.shape[0] - b.shape[0]) > 1 or abs(a.shape[1] - b.shape[1]) > 1:
        return False
    h, w = max(a.shape[0], b.shape[0]), max(a.shape[1], b.shape[1])
    pa, pb = np.zeros((h, w), bool), np.zeros((h, w), bool)
    pa[:a.shape[0], :a.shape[1]] = a
    pb[:b.shape[0], :b.shape[1]] = b
    return (pa ^ pb).sum() <= max(4, 0.01 * max(a.sum(), b.sum()))


def count_parts(ink):
    """Number of separate pieces of ink, corners included."""
    parent = []

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    above = []
    for row in ink:
        edges = np.flatnonzero(np.diff(np.concatenate(([0], row.astype(np.int8), [0]))))
        here = []
        for a, b in zip(edges[::2], edges[1::2]):
            label = len(parent)
            parent.append(label)
            for c, d, other in above:
                if a <= d and c <= b:
                    parent[root(label)] = root(other)
            here.append((a, b, label))
        above = here
    return len({root(i) for i in range(len(parent))})


def grow(ink, n):
    """The picture with its ink made n pixels thicker on every side."""
    ink = np.pad(ink, n)
    for axis in (0, 1):
        thin = ink
        for i in range(1, n + 1):
            ink = ink | np.roll(thin, i, axis) | np.roll(thin, -i, axis)
    return ink


def check_beside_lam(shaper, cmap):
    """Pairs where a dot that is clear on its own runs into the lam written before it."""
    found = []
    for dotted, plain in BESIDE_LAM:
        if any(ord(c) not in cmap for c in dotted + plain + 'ل'):
            continue

        def dots(before, after):
            with_dots, without = (count_parts(grow(shaper.draw(before + c + after), _CLOSE)) for c in (dotted, plain))
            return with_dots - without
        if any(dots('ل', after) < dots(ZWJ, after) for after in ('', ZWJ)):
            found.append('ل' + dotted)
    return found


def check_dots(shaper, cmap):
    """[(letters that look the same, position)]"""
    found = []
    for letters, positions in DOT_GROUPS:
        letters = [c for c in letters if ord(c) in cmap]
        for position in positions:
            before, after = _CONTEXT[position]
            pictures = [(c, shaper.draw(before + c + after)) for c in letters]
            while pictures:
                (first, ink), rest = pictures[0], pictures[1:]
                twins = [c for c, other in rest if same_ink(ink, other)]
                if twins:
                    found.append((first + ''.join(twins), position))
                pictures = [p for p in rest if p[0] not in twins]
    return found


def joins(shaper):
    """Does a letter change its shape inside a word?"""
    alone = shaper.shape('ع')[0][0].codepoint
    return any(info.codepoint != alone for info, _ in shaper.shape('ععع'))


def places_marks(shaper):
    """Are marks attached to letters? Without anchors they get no offset of their own on a tall and a deep letter."""
    def spot(letter):
        glyphs = shaper.shape(letter + '\u064e')
        return [(p.x_offset, p.y_offset) for _, p in glyphs]
    return len(shaper.shape('ل\u064e')) == 1 or spot('ل') != spot('د') or any(any(o) for o in spot('ل'))


def _load(path):
    font = TTFont(path, fontNumber=0)
    if font.flavor or path.lower().endswith(('.ttc', '.otc')):
        font.flavor = None
        out = io.BytesIO()
        font.save(out)
        return font, out.getvalue()
    with open(path, 'rb') as f:
        return font, f.read()


def examine(path):
    font, data = _load(path)
    cmap = font.getBestCmap() or {}
    problems = []

    def add(level, code, message):
        problems.append({'level': level, 'code': code, 'message': message})

    for group, chars, level in COVERAGE:
        missing = [c for c in chars if ord(c) not in cmap]
        if missing:
            names = 'all' if len(missing) == len(chars) else ' '.join(f'◌{c}' if c in MARKS else c for c in missing)
            add(level, 'missing', f'{group}: missing {names}')

    weights = []
    if not all(ord(c) not in cmap for c in LETTERS):
        shaper = Shaper(data)
        if not joins(shaper):
            add('error', 'no-joining', 'Letters do not join: the font has no Arabic shaping')
        if '\u064e' in map(chr, cmap) and not places_marks(shaper):
            add('warning', 'marks', 'Vowel marks are not attached to letters')
        axis = next((a for a in font['fvar'].axes if a.axisTag == 'wght'), None) if 'fvar' in font else None
        weights = sorted({axis.minValue, axis.defaultValue, axis.maxValue}) if axis else [None]
        same, touching = {}, {}
        for weight in weights:
            if weight is not None:
                shaper.set_weight(weight)
            for letters, position in check_dots(shaper, cmap):
                same.setdefault(letters, {}).setdefault(position, []).append(weight)
            for pair in check_beside_lam(shaper, cmap):
                touching.setdefault(pair, set()).add(weight)

        def only_at(seen):
            return '' if len(seen) == len(weights) else f' (weight {", ".join(f"{w:g}" for w in sorted(seen))})'
        for letters, positions in same.items():
            where = ', '.join(positions)
            only = only_at({w for ws in positions.values() for w in ws})
            add('error', 'lost-dots', f'{" and ".join(letters)} look the same: {where}{only}')

        for pair, seen in touching.items():
            add('warning', 'dot-near-lam', f'In {pair} the dot nearly touches the lam and disappears at small sizes{only_at(seen)}')

    hhea = font['hhea']
    line = (hhea.ascent - hhea.descent + hhea.lineGap) / font['head'].unitsPerEm
    if line > 1.6:
        add('info', 'tall-line', f'Tall natural line: {line:.2f} times the size. Set the line height yourself')
    fs_type = font['OS/2'].fsType if 'OS/2' in font else 0
    if fs_type & 0x2:
        add('warning', 'embedding', 'The font forbids embedding in documents')
    order = {'error': 0, 'warning': 1, 'info': 2}
    problems.sort(key=lambda p: order[p['level']])
    return {
        'file': path,
        'name': font['name'].getDebugName(4) or path,
        'ok': not any(p['level'] == 'error' for p in problems),
        'line_height': round(line, 3),
        'weights_checked': [w for w in weights if w is not None],
        'problems': problems,
    }


def main(argv=None):
    cli = argparse.ArgumentParser(prog='arabic-font-doctor', description='Check whether a font is safe for Arabic text.')
    cli.add_argument('fonts', nargs='+', metavar='font', help='.ttf, .otf, .ttc, .woff or .woff2')
    cli.add_argument('--json', action='store_true')
    cli.add_argument('--version', action='version', version=__version__)
    args = cli.parse_args(argv)
    reports, unreadable = [], False
    for path in args.fonts:
        try:
            reports.append(examine(path))
        except (OSError, TTLibError, KeyError, ImportError) as e:
            unreadable = True
            print(f'cannot read {path}: {e}', file=sys.stderr)
    if args.json:
        print(json.dumps(reports, ensure_ascii=False, indent=2))
    else:
        for r in reports:
            print(f"{'OK    ' if r['ok'] else 'ERROR '} {r['name']}")
            for p in r['problems']:
                print(f"         {p['level']:8} {p['message']}")
    return 2 if unreadable else int(not all(r['ok'] for r in reports))


if __name__ == '__main__':
    sys.exit(main())
