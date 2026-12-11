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

try:
    import svgelements  # noqa: F401
    HAVE_SVG = True
except ImportError:
    HAVE_SVG = False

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

    def test_fixed_size_gives_that_capital_height(self):
        for cap in (3, 4, 5, 6):
            pts = points(hw.render('HHH', 'postkarte', cap_mm=cap))
            ys = [y for _, y in pts]
            self.assertAlmostEqual(max(ys) - min(ys), cap, delta=0.05)

    def test_var_is_unchanged_by_the_size_parameter(self):
        self.assertEqual(hw.render(ADDRESS, 'adress'), hw.render(ADDRESS, 'adress', cap_mm=None))

    def test_fixed_size_is_not_shrunk_when_it_does_not_fit(self):
        hw.render(ADDRESS, 'adress', cap_mm=3)                       # fits at 3 mm
        with self.assertRaisesRegex(hw.Rejected, 'does not fit at 6 mm'):
            hw.render(ADDRESS, 'adress', cap_mm=6)
        hw.render(ADDRESS, 'adress')                                 # but var finds a size

    def test_fixed_size_wraps_long_lines_inside_the_margins(self):
        pts = points(hw.render('Dies ist ein langer Satz der umbrochen wird', 'halbe', cap_mm=4))
        self.assertLessEqual(max(x for x, _ in pts), 148 - hw.MARGIN_MM + 0.5)
        self.assertLessEqual(max(y for _, y in pts), 52 - hw.MARGIN_MM + 0.5)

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
        for size, code in (('4', 0), ('var', 0), ('abc', 2), ('0', 2), ('99', 2)):
            r = subprocess.run([sys.executable, hw.__file__, '--format', 'postkarte', '--size', size, '--out', out],
                               input=b'Hallo', capture_output=True)
            self.assertEqual(r.returncode, code, (size, r.stdout))


@unittest.skipUnless(HAVE_SVG, 'needs svgelements (run in the AxiDraw venv)')
class NormTest(unittest.TestCase):
    """Normschrift (ISO 3098, NormStroke)."""

    def r(self, text, fmt='postkarte', cap=None):
        return hw.render(text, fmt, 'norm', cap)

    def test_german_and_french_characters_are_available(self):
        g = hw.NormGlyphs()
        for c in 'ÄÖÜäöüéèêàâçëïÉÀÈÊÎÔîô0123456789.,;:!?()-/&@':
            self.assertIsNotNone(g.get(c), c)

    def test_unsupported_character_is_rejected_by_name(self):
        with self.assertRaisesRegex(hw.Rejected, 'cannot be drawn: €'):
            self.r('Preis 5 €')

    def test_sharp_s_is_written_ss_as_in_the_handwriting(self):
        self.assertEqual(self.r('Strasse').count('<path'), self.r('Straße').count('<path'))

    def test_text_stays_inside_the_margins_in_every_format(self):
        for fmt, (fw, fh) in hw.FORMATS.items():
            pts = points(self.r(ADDRESS, fmt))
            self.assertGreaterEqual(min(x for x, _ in pts), hw.MARGIN_MM - 0.05, fmt)
            self.assertGreaterEqual(min(y for _, y in pts), hw.MARGIN_MM - 0.05, fmt)
            self.assertLessEqual(max(x for x, _ in pts), fw - hw.MARGIN_MM + 0.05, fmt)
            self.assertLessEqual(max(y for _, y in pts), fh - hw.MARGIN_MM + 0.05, fmt)

    def test_accented_capital_on_the_first_line_stays_inside_the_margin(self):
        # its dots reach well above the cap line; the first line is moved down so they stay inside
        for text in ('ÄÖÜ\nxx', 'Éa', 'Ôl'):
            pts = points(self.r(text, 'adress'))
            self.assertGreaterEqual(min(y for _, y in pts), hw.MARGIN_MM - 0.05, text)

    def test_first_letter_starts_at_the_margin(self):
        for text in ('Hallo', 'Ilse', 'Zeit'):
            self.assertAlmostEqual(min(x for x, _ in points(self.r(text, 'adress'))), hw.MARGIN_MM, delta=0.6)

    def test_umlaut_u_has_two_dots_and_is_not_the_fonts_tilde_glyph(self):
        n = lambda t: self.r(t).count('<path')
        self.assertEqual(n('ü'), n('u') + 2)
        self.assertEqual(n('ä'), n('a') + 2)

    def test_arcs_are_flattened_and_end_on_the_glyph_end_point(self):
        g = hw.NormGlyphs()
        _, strokes = g.get('o')
        self.assertGreater(len(strokes[0]), 12)                       # arcs became many short lines
        raw_adv, d = g._d['o']
        k = hw.CAP_UNITS / g.CAP
        import re
        first = [float(v) for v in re.match(r'M\s*([\d.]+)[ ,]([\d.]+)', d).groups()]
        self.assertAlmostEqual(strokes[0][0][0], first[0] * k, 3)
        self.assertAlmostEqual(strokes[0][0][1], 9.0 - (first[1] - g.BASE) * k, 3)
        self.assertAlmostEqual(g.get('o')[0], raw_adv * k, 3)

    def test_capital_letters_are_21_units_high_on_the_baseline(self):
        _, strokes = hw.NormGlyphs().get('H')
        ys = [y for s in strokes for _, y in s]
        self.assertAlmostEqual(max(ys), 9.0, 2)                       # baseline
        self.assertAlmostEqual(min(ys), 9.0 - hw.CAP_UNITS, 2)        # cap line

    def test_hyphen_keeps_its_own_length(self):
        g = hw.NormGlyphs()
        adv, strokes = g.get('-')
        self.assertAlmostEqual(adv, g._d['-'][0] * g._k, 3)

    def test_fixed_size_gives_that_capital_height(self):
        for cap in (3, 4, 5, 6):
            ys = [y for _, y in points(self.r('HHH', 'postkarte', cap))]
            self.assertAlmostEqual(max(ys) - min(ys), cap, delta=0.05)

    def test_fixed_size_that_does_not_fit_is_rejected(self):
        self.r(ADDRESS, 'adress', 3)
        with self.assertRaisesRegex(hw.Rejected, 'does not fit at 6 mm'):
            self.r(ADDRESS, 'adress', 6)

    def test_lines_are_further_apart_than_in_the_handwriting(self):
        # ISO 3098 line distance 1.7 x the capital height
        ys = lambda svg: sorted({round(y, 1) for _, y in points(svg)})
        self.assertGreater(hw.FONTS['norm']['pitch'], hw.FONTS['hand']['pitch'])

    def test_cli_font_option(self):
        import subprocess
        out = os.path.join(tempfile.mkdtemp(), 'o.svg')
        for font, code in (('norm', 0), ('hand', 0)):
            r = subprocess.run([sys.executable, hw.__file__, '--format', 'adress', '--font', font, '--out', out],
                               input=b'Hallo', capture_output=True)
            self.assertEqual(r.returncode, code, (font, r.stdout, r.stderr))


@unittest.skipUnless(HAVE_FONT, 'needs the hershey-fonts package (run in the AxiDraw venv)')
class HandStillTheSameTest(unittest.TestCase):
    def test_hand_alias_equals_the_old_default(self):
        self.assertEqual(hw.render(ADDRESS, 'adress', 'hand'), hw.render(ADDRESS, 'adress'))
        self.assertEqual(hw.render(ADDRESS, 'adress', 'cursive'), hw.render(ADDRESS, 'adress'))


if __name__ == '__main__':
    unittest.main()
