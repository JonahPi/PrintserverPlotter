import os, re, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plot_svg as ps


def svg(body, attrs='width="100mm" height="100mm" viewBox="0 0 100 100"'):
    f = tempfile.NamedTemporaryFile('w', suffix='.svg', delete=False, encoding='utf-8')
    f.write(f'<svg xmlns="http://www.w3.org/2000/svg" {attrs}>{body}</svg>')
    f.close()
    return f.name


def coords(text):
    return [tuple(map(float, m)) for m in re.findall(r'(-?[\d.]+)[ ,](-?[\d.]+)', re.search(r' d="([^"]+)"', text).group(1))]


class T(unittest.TestCase):
    def norm(self, body, attrs=None, rotate=0):
        p = svg(body, **({'attrs': attrs} if attrs else {}))
        try:
            return ps.normalise(p, rotate)
        finally:
            os.remove(p)

    def test_default_moves_the_drawing_to_the_pen(self):
        text, w, h = self.norm('<path d="M 20 30 L 40 30 L 40 50" fill="none" stroke="black"/>')
        first = coords(text)[0]
        self.assertAlmostEqual(first[0], 0, 2); self.assertAlmostEqual(first[1], 0, 2)
        self.assertAlmostEqual(w, 20, 2); self.assertAlmostEqual(h, 20, 2)

    def test_frame_keeps_the_place_inside_the_field(self):
        attrs = 'width="148mm" height="105mm" viewBox="0 0 148 105" data-pen-frame="148x105"'
        text, w, h = self.norm('<path d="M 5 7 L 40 7" fill="none" stroke="black"/>', attrs)
        first = coords(text)[0]
        self.assertAlmostEqual(first[0], 5, 2); self.assertAlmostEqual(first[1], 7, 2)
        self.assertAlmostEqual(w, 148, 2); self.assertAlmostEqual(h, 105, 2)

    def test_frame_with_rotation_puts_the_field_corner_where_the_plain_drawing_corner_goes(self):
        attrs = 'width="148mm" height="105mm" viewBox="0 0 148 105" data-pen-frame="148x105"'
        text, w, h = self.norm('<path d="M 0 0 L 40 0" fill="none" stroke="black"/>', attrs, rotate=90)
        pts = coords(text)
        self.assertAlmostEqual(w, 105, 2); self.assertAlmostEqual(h, 148, 2)      # turned frame
        # the field's top-left corner (0,0) ends at the top-right of the turned frame
        self.assertAlmostEqual(pts[0][0], 105, 2); self.assertAlmostEqual(pts[0][1], 0, 2)

    def test_same_text_gives_the_same_place_whatever_the_first_letter(self):
        attrs = 'width="74mm" height="52mm" viewBox="0 0 74 52" data-pen-frame="74x52"'
        a = coords(self.norm('<path d="M 5 5 L 20 5" fill="none" stroke="black"/>', attrs, rotate=90)[0])[0]
        b = coords(self.norm('<path d="M 5 12 L 20 12" fill="none" stroke="black"/>', attrs, rotate=90)[0])[0]
        self.assertAlmostEqual(a[0] - b[0], 7, 2)      # 7 mm lower in the field = 7 mm further along

    def test_drawing_outside_the_frame_is_rejected(self):
        attrs = 'width="74mm" height="52mm" viewBox="0 0 74 52" data-pen-frame="74x52"'
        with self.assertRaisesRegex(ps.Rejected, 'does not fit into its 74 x 52 mm field'):
            self.norm('<path d="M 5 5 L 90 5" fill="none" stroke="black"/>', attrs)

    def test_frame_larger_than_the_plotter_area_is_rejected(self):
        attrs = 'width="320mm" height="100mm" viewBox="0 0 320 100" data-pen-frame="320x100"'
        with self.assertRaisesRegex(ps.Rejected, 'plotter area'):
            self.norm('<path d="M 5 5 L 20 5" fill="none" stroke="black"/>', attrs)

    def test_bad_frame_attribute(self):
        with self.assertRaisesRegex(ps.Rejected, 'data-pen-frame'):
            self.norm('<path d="M 5 5 L 20 5" fill="none" stroke="black"/>',
                      'width="50mm" height="50mm" viewBox="0 0 50 50" data-pen-frame="abc"')


if __name__ == '__main__':
    unittest.main()
