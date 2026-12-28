import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

import numpy as np
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import arabic_font_doctor as doctor  # noqa: E402

BODY = {}
for i, group in enumerate(['حجخ', 'دذ', 'رز', 'سش', 'صض', 'طظ', 'عغ', 'بتثني', 'فق', 'هة']):
    for c in group:
        BODY[c] = i
DOTS = dict(zip('جخذزشضظغبتثنيفقة', [(-1, 1), (1, 1), (1, 1), (1, 1), (1, 3), (1, 1), (1, 1), (1, 1), (-1, 1), (1, 2), (1, 3), (1, 1), (-1, 2), (1, 1), (1, 2), (1, 2)]))


def box(pen, x, y, w, h):
    pen.moveTo((x, y))
    for p in ((x, y + h), (x + w, y + h), (x + w, y)):
        pen.lineTo(p)
    pen.closePath()


def make_font(path, dotless='', joining=True, skip='', near_lam=False, flavor=None):
    """A font of rectangles: one body for each group, small squares for the dots."""
    chars = [c for c in doctor.LETTERS + '،؛؟' if c not in skip]
    names = {c: f'uni{ord(c):04X}' for c in chars}
    order = ['.notdef', 'space', 'zwj'] + list(names.values()) + [n + '.join' for n in names.values()]
    glyphs = {n: TTGlyphPen(None).glyph() for n in ('.notdef', 'space', 'zwj')}
    for c, n in names.items():
        for suffix, height in (('', 300), ('.join', 250)):
            pen = TTGlyphPen(None)
            box(pen, 0, 0, 300 + 20 * BODY.get(c, 12), 800 if c == 'ل' else height)
            if c in DOTS and c not in dotless:
                side, count = DOTS[c]
                for k in range(count):
                    x = 450 if near_lam and c == 'خ' else 30
                    box(pen, x + 90 * k, 500 if side > 0 else -200, 60, 60)
            glyphs[n + suffix] = pen.glyph()
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({32: 'space', 0x200D: 'zwj', **{ord(c): n for c, n in names.items()}})
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({n: (0 if n == 'zwj' else 520, 0) for n in order})
    fb.setupHorizontalHeader(ascent=900, descent=-300)
    fb.setupNameTable({'familyName': 'Test', 'styleName': 'Regular', 'fullName': 'Test Regular'})
    fb.setupOS2()
    fb.setupPost()
    if joining:
        rules = ' '.join(f'sub {n} by {n}.join;' for n in names.values())
        addOpenTypeFeaturesFromString(fb.font, 'languagesystem arab dflt;\n' + '\n'.join(f'feature {t} {{ {rules} }} {t};' for t in ('init', 'medi', 'fina')))
    fb.font.flavor = flavor
    fb.font.save(path)


class Doctor(unittest.TestCase):
    def report(self, name='f.ttf', **kw):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, name)
            make_font(path, **kw)
            return doctor.examine(path)

    def messages(self, report, code):
        return [p['message'] for p in report['problems'] if p['code'] == code]

    def test_good_font(self):
        r = self.report()
        self.assertTrue(r['ok'], r['problems'])
        self.assertEqual(self.messages(r, 'dot-near-lam'), [])
        self.assertEqual(r['line_height'], 1.2)

    def test_lost_dot(self):
        r = self.report(dotless='خ')
        self.assertFalse(r['ok'])
        self.assertEqual(self.messages(r, 'lost-dots'), ['ح and خ look the same: isolated, initial, medial, final'])

    def test_no_joining(self):
        self.assertTrue(self.messages(self.report(joining=False), 'no-joining'))

    def test_missing_letter(self):
        r = self.report(skip='ظ')
        self.assertFalse(r['ok'])
        self.assertIn('Arabic letters: missing ظ', self.messages(r, 'missing'))

    def test_dot_near_lam(self):
        self.assertEqual(len(self.messages(self.report(near_lam=True), 'dot-near-lam')), 1)

    def test_web_font(self):
        self.assertTrue(self.report(name='f.woff', flavor='woff')['ok'])

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as d:
            good, bad = os.path.join(d, 'g.ttf'), os.path.join(d, 'b.ttf')
            make_font(good)
            make_font(bad, dotless='ذ')
            junk = os.path.join(d, 'j.ttf')
            with open(junk, 'w') as f:
                f.write('not a font')
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(doctor.main([good, '--json']), 0)
                self.assertTrue(json.loads(out.getvalue())[0]['ok'])
                self.assertEqual(doctor.main([good, bad]), 1)
                self.assertEqual(doctor.main([junk]), 2)
                self.assertEqual(doctor.main([os.path.join(d, 'none.ttf')]), 2)


class Drawing(unittest.TestCase):
    def test_overlaps_stay_solid_and_holes_stay_open(self):
        def square(a, b, clockwise):
            p = [(a, a), (a, b), (b, b), (b, a), (a, a)]
            p = p if clockwise else p[::-1]
            return [(*p[i], *p[i + 1]) for i in range(4)]
        self.assertTrue(doctor.rasterize(np.array(square(0, 20, True) + square(5, 15, True), float)).all())
        ring = doctor.rasterize(np.array(square(0, 20, True) + square(5, 15, False), float))
        self.assertEqual(ring.sum(), 400 - 100)

    def test_count_parts(self):
        ink = np.array([[1, 0, 1], [0, 1, 0], [0, 0, 0], [1, 1, 1]], bool)
        self.assertEqual(doctor.count_parts(ink), 2)


if __name__ == '__main__':
    unittest.main()
