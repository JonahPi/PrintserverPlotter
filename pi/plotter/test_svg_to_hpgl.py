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
        P = pts(h)
        self.assertEqual((min(x for x, _ in P), min(y for _, y in P)), (0, 0))
        self.assertEqual(max(x for x, _ in P), 4000)

    def test_pixel_only_96dpi(self):
        _, (w, _) = self.run_('<rect width="96" height="96"/>', attrs='width="96" height="96"')
        self.assertAlmostEqual(w, 25.4, 2)

    def test_text_rejected(self):
        with self.assertRaisesRegex(ConversionError, 'Convert text to paths'):
            self.run_('<text>Hi</text>')

    def test_too_wide(self):
        with self.assertRaisesRegex(ConversionError, 'maximum'):
            self.run_('<rect width="1500" height="10"/>', attrs='width="1500mm" height="10mm" viewBox="0 0 1500 10"')

    def test_inner_first(self):
        h, _ = self.run_('<rect x="0" y="0" width="100" height="100"/><rect x="40" y="40" width="20" height="20"/>')
        pd = [c for c in h.split(';') if c.startswith('PU')]
        first = pts(pd[0])[0]
        self.assertEqual(first, (1600, 2400))  # inner square start (40,40)mm, y flipped
