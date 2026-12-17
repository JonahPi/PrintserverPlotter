import os, re, tempfile, unittest
from plotter.svg_to_hpgl import convert, ConversionError, Settings

def svg(body, attrs='width="100mm" height="100mm" viewBox="0 0 100 100"'):
    f = tempfile.NamedTemporaryFile('w', suffix='.svg', delete=False)
    f.write(f'<svg xmlns="http://www.w3.org/2000/svg" {attrs}>{body}</svg>'); f.close()
    return f.name

def pts(hpgl):
    return [tuple(map(int, m)) for m in re.findall(r'(\d+),(\d+)', hpgl)]

class T(unittest.TestCase):
    def run_(self, body, **kw):
        p = svg(body, **kw)
        try: return convert(p)
        finally: os.remove(p)

    def test_square_100mm(self):
        h, (w, hh) = self.run_('<rect x="10" y="10" width="100" height="100"/>', attrs='width="150mm" height="150mm" viewBox="0 0 150 150"')
        self.assertAlmostEqual(w, 100, 2); self.assertAlmostEqual(hh, 100, 2)
        P = pts(h)[:-1]                                  # the last move parks the head beyond the cut
        self.assertEqual((min(x for x, _ in P), min(y for _, y in P)), (0, 0))
        self.assertEqual((max(x for x, _ in P), max(y for _, y in P)), (4000, 4000))
        self.assertEqual(pts(h)[-1], (4400, 0))

    def test_pixel_only_96dpi(self):
        _, (w, _) = self.run_('<rect width="96" height="96"/>', attrs='width="96" height="96"')
        self.assertAlmostEqual(w, 25.4, 2)

    def test_text_rejected(self):
        with self.assertRaisesRegex(ConversionError, 'Convert text to paths'):
            self.run_('<text>Hi</text>')

    def test_invisible_text_ignored(self):
        rect = '<rect width="10" height="10"/>'
        for hidden in ('<text style="display:none">Hi</text>',
                       '<text display="none">Hi</text>',
                       '<text style="fill:red; visibility:hidden">Hi</text>',
                       '<g style="display:none"><text><tspan>Hi</tspan></text></g>'):
            hpgl, _ = self.run_(rect + hidden)
            self.assertTrue(hpgl.startswith('IN;'), hidden)

    def test_empty_text_ignored(self):
        rect = '<rect width="10" height="10"/>'
        for empty in ('<text style="display:inline;fill:#ffffff"/>', '<text>  </text>',
                      '<text><tspan> </tspan></text>'):
            hpgl, _ = self.run_(rect + empty)
            self.assertTrue(hpgl.startswith('IN;'), empty)

    def test_text_already_converted_to_a_path_is_ignored(self):
        """Inkscape keeps the original text next to the path (aria-label) when it converts it."""
        path = '<path aria-label="Hallo" d="M 10,10 H 50 V 40 H 10 Z"/>'
        for left in ('<text style="fill:#ffffff"><tspan>Hallo</tspan></text><text/>',
                     '<text><tspan><tspan dx="1 2">Hallo</tspan></tspan></text>'):
            h, size = self.run_(path + left)
            self.assertAlmostEqual(size[0], 40, 2)

    def test_other_text_next_to_a_converted_one_still_rejected(self):
        path = '<path aria-label="Hallo" d="M 10,10 H 50 V 40 H 10 Z"/>'
        for text in ('<text>Welt</text>', '<text>Hallo</text><text>Welt</text>'):
            with self.assertRaisesRegex(ConversionError, 'Convert text to paths'):
                self.run_(path + text)

    def test_visible_text_next_to_hidden_still_rejected(self):
        with self.assertRaisesRegex(ConversionError, 'Convert text to paths'):
            self.run_('<text style="display:none">a</text><text>b</text>')

    def test_hidden_image_still_rejected(self):
        with self.assertRaisesRegex(ConversionError, 'Images cannot be cut'):
            self.run_('<image style="display:none"/>')

    def test_too_high_is_rejected(self):                # height runs along the knife, HPGL Y (1200 mm)
        with self.assertRaisesRegex(ConversionError, 'high; maximum is 1200'):
            self.run_('<rect width="10" height="1500"/>', attrs='width="10mm" height="1500mm" viewBox="0 0 10 1500"')

    def test_long_banner_is_accepted(self):              # width runs along the roll: no limit
        h, (w, hh) = self.run_('<rect width="3000" height="100"/>', attrs='width="3000mm" height="100mm" viewBox="0 0 3000 100"')
        self.assertAlmostEqual(w, 3000, 1)

    def test_axes_mapping(self):                         # SVG x -> roll (HPGL X), SVG y -> knife (HPGL Y)
        h, _ = self.run_('<path d="M0 0 L100 0 L100 50" fill="none"/>')
        self.assertEqual(pts(h), [(0, 0), (4000, 0), (4000, 2000), (4400, 0)])   # last move: 10 mm beyond the cut along the roll (X)

    def test_flip_flags_mirror_directions(self):
        import tempfile, os
        p = svg('<path d="M0 0 L100 0 L100 50" fill="none"/>')
        try:
            h, _ = convert(p, Settings(flip_knife=True))
            self.assertEqual(pts(h), [(0, 2000), (4000, 2000), (4000, 0), (4400, 0)])
            h, _ = convert(p, Settings(flip_roll=True))
            self.assertEqual(pts(h), [(4000, 0), (0, 0), (0, 2000), (4400, 0)])
        finally:
            os.remove(p)

    def test_inner_first(self):
        h, _ = self.run_('<rect x="0" y="0" width="100" height="100"/><rect x="40" y="40" width="20" height="20"/>')
        pd = [c for c in h.split(';') if c.startswith('PU')]
        first = pts(pd[0])[0]
        self.assertEqual(first, (1600, 1600))  # inner square starts at (40,40) mm
