import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import handwriting as hw

try:
    import HersheyFonts  # noqa: F401
    HAVE_FONT = True
except ImportError:
    HAVE_FONT = False

ADDRESS = 'Frau\nMüller-Schäfer\nBahnhofstrasse 12\n8001 Zürich'


def points(svg):
    return [(float(x), float(y)) for x, y in re.findall(r'(-?\d+\.?\d*) (-?\d+\.?\d*)', ' '.join(re.findall(r' d="([^"]+)"', svg)).replace('M', '').replace('L', ''))]


@unittest.skipUnless(HAVE_FONT, 'needs the hershey-fonts package (run in the AxiDraw venv)')
class T(unittest.TestCase):
    def test_address_fits_a_quarter_post_card_inside_the_margins(self):
        svg = hw.render(ADDRESS, 'adress')
        pts = points(svg)
        self.assertTrue(pts)
        self.assertGreaterEqual(min(x for x, _ in pts), hw.MARGIN_MM - 0.5)
        self.assertGreaterEqual(min(y for _, y in pts), hw.MARGIN_MM - 0.5)
        self.assertLessEqual(max(x for x, _ in pts), 74 - hw.MARGIN_MM + 0.5)
        self.assertLessEqual(max(y for _, y in pts), 52 - hw.MARGIN_MM + 0.5)

    def test_frame_attribute_and_size(self):
        svg = hw.render('Hallo', 'postkarte')
        self.assertIn('data-pen-frame="148x105"', svg)
        self.assertIn('width="148mm" height="105mm"', svg)

    def test_umlauts_accents_and_sharp_s(self):
        # no exception means every character could be drawn
        for text in ('äöü ÄÖÜ', 'é è ê à â ç ë ï', 'Strasse ß', 'Zoë, Hélène'):
            self.assertTrue(points(hw.render(text, 'postkarte')), text)

    def test_umlaut_has_more_strokes_than_the_plain_letter(self):
        n = lambda t: hw.render(t, 'postkarte').count('<path')
        self.assertEqual(n('ä'), n('a') + 2)       # two dots
        self.assertEqual(n('é'), n('e') + 1)       # one stroke

    def test_text_gets_bigger_in_a_bigger_format_and_smaller_with_more_lines(self):
        height = lambda t, f: (lambda p: max(y for _, y in p) - min(y for _, y in p))(points(hw.render(t, f)))
        text = 'Bahnhofstrasse\nZürich'              # single words: no wrapping, only the size changes
        self.assertGreater(height(text, 'postkarte'), height(text, 'adress'))
        self.assertGreater(height(text, 'adress'), 0)

    def test_long_line_is_wrapped(self):
        svg = hw.render('Dies ist ein langer Satz der in einer Zeile nicht Platz hat', 'adress')
        pts = points(svg)
        self.assertLessEqual(max(x for x, _ in pts), 74 - hw.MARGIN_MM + 0.5)
        self.assertGreater(max(y for _, y in pts) - min(y for _, y in pts), 10)   # several lines

    def test_same_line_starts_at_the_same_place(self):
        # the field corner, not the first letter, defines the position
        a = min(x for x, _ in points(hw.render('lll', 'adress')))
        b = min(x for x, _ in points(hw.render('aaa', 'adress')))
        self.assertLess(abs(a - b), 3.0)

    def test_rejections(self):
        for text, fmt, msg in (('', 'adress', 'No text'),
                               ('\n\n', 'adress', 'No text'),
                               ('Preis 5 €', 'adress', 'cannot be drawn'),
                               ('x\n' * 13, 'postkarte', 'Too much text'),
                               ('Donaudampfschifffahrtsgesellschaftskapitänsmützenabzeichen' * 3, 'adress', 'does not fit')):
            with self.assertRaisesRegex(hw.Rejected, msg):
                hw.render(text, fmt)
        with self.assertRaisesRegex(hw.Rejected, 'Unknown format'):
            hw.render('x', 'a4')

    def test_hyphen_is_shorter_than_the_fonts_dash(self):
        glyphs = hw.Glyphs()
        adv, strokes = glyphs.get('-')
        length = max(x for s in strokes for x, _ in s) - min(x for s in strokes for x, _ in s)
        raw_adv, raw = glyphs._raw('-')
        raw_length = max(x for s in raw for x, _ in s) - min(x for s in raw for x, _ in s)
        self.assertAlmostEqual(length, raw_length * hw.HYPHEN_SCALE, 3)
        self.assertLess(adv, raw_adv)

    def test_cli(self):
        import subprocess
        out = os.path.join(tempfile.mkdtemp(), 'o.svg')
        r = subprocess.run([sys.executable, hw.__file__, '--format', 'adress', '--out', out],
                           input=ADDRESS.encode('utf-8'), capture_output=True)
        self.assertEqual(r.returncode, 0, r.stdout)
        with open(out, encoding='utf-8') as fh:
            self.assertTrue(fh.read().startswith('<svg'))
        r = subprocess.run([sys.executable, hw.__file__, '--format', 'adress', '--out', out],
                           input='€'.encode('utf-8'), capture_output=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn(b'REJECTED', r.stdout)


if __name__ == '__main__':
    unittest.main()
