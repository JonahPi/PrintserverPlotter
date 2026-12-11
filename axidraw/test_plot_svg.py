import os, re, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plot_svg as ps


def svg(body, attrs='width="100mm" height="100mm" viewBox="0 0 100 100"'):
    f = tempfile.NamedTemporaryFile('w', suffix='.svg', delete=False, encoding='utf-8')
    f.write(f'<svg xmlns="http://www.w3.org/2000/svg" {attrs}>{body}</svg>')
    f.close()
    return f.name


def coords(text):
    return [tuple(map(float, m)) for m in re.findall(r'(-?[\d.]+(?:[eE][-+]?\d+)?)[ ,](-?[\d.]+(?:[eE][-+]?\d+)?)', re.search(r' d="([^"]+)"', text).group(1))]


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

    # ── frame (Rahmen): outline only, pen never down ────────────────────────────

    def frame_norm(self, body, attrs, rotate=90):
        p = svg(body, attrs=attrs)
        q = None
        try:
            q = svg('', attrs='width="1mm" height="1mm"')
            with open(q, 'w', encoding='utf-8') as f:
                f.write(ps.frame_svg(p))
            return ps.normalise(q, rotate)
        finally:
            os.remove(p)
            if q: os.remove(q)

    def test_frame_of_a_text_field_has_the_fields_size_and_is_rotated_like_a_plot(self):
        attrs = 'width="74mm" height="52mm" viewBox="0 0 74 52" data-pen-frame="74x52"'
        text, w, h = self.frame_norm('<path d="M 5 5 L 20 5" fill="none" stroke="black"/>', attrs)
        self.assertAlmostEqual(w, 52, 2); self.assertAlmostEqual(h, 74, 2)         # turned like the plot
        pts = coords(text)
        self.assertEqual(len(pts), 4)                                              # four corners ...
        self.assertIn('Z', re.search(r' d="([^"]+)"', text).group(1).upper())      # ... closed: four sides
        # all four sides are strictly inside the page: pyaxidraw drops edges lying on its border
        self.assertGreater(min(min(x, y) for x, y in pts), 0.05)
        self.assertAlmostEqual(min(x for x, _ in pts), 0.1, 2)
        self.assertAlmostEqual(max(x for x, _ in pts), 52 - 0.1, 2)
        self.assertAlmostEqual(max(y for _, y in pts), 74 - 0.1, 2)

    def test_frame_of_a_plain_drawing_is_its_bounding_box_at_the_pen(self):
        attrs = 'width="100mm" height="100mm" viewBox="0 0 100 100"'
        text, w, h = self.frame_norm('<path d="M 20 30 L 60 30 L 60 50" fill="none" stroke="black"/>', attrs, rotate=0)
        self.assertAlmostEqual(w, 40, 2); self.assertAlmostEqual(h, 20, 2)
        self.assertAlmostEqual(min(x for x, _ in coords(text)), 0.1, 2)

    def test_frame_matches_the_plot_start_position_of_the_same_file(self):
        attrs = 'width="74mm" height="52mm" viewBox="0 0 74 52" data-pen-frame="74x52"'
        body = '<path d="M 5 5 L 20 5" fill="none" stroke="black"/>'
        plot = coords(self.norm(body, attrs, rotate=90)[0])
        _, pw, ph = self.norm(body, attrs, rotate=90)
        _, fw, fh = self.frame_norm(body, attrs)
        self.assertAlmostEqual(pw, fw, 2); self.assertAlmostEqual(ph, fh, 2)       # same page = same origin

    def test_frame_too_big_for_the_plotter_is_rejected(self):
        attrs = 'width="320mm" height="100mm" viewBox="0 0 320 100" data-pen-frame="320x100"'
        with self.assertRaisesRegex(ps.Rejected, 'plotter area'):
            self.frame_norm('<path d="M 5 5 L 20 5" fill="none" stroke="black"/>', attrs)

    def test_pen_never_down_sets_down_equal_to_up(self):
        class O: pen_pos_up = 60; pen_pos_down = 40; speed_penup = 75; speed_pendown = 25; pen_delay_down = 150
        o = O()
        ps.pen_never_down(o)
        self.assertEqual(o.pen_pos_down, o.pen_pos_up)
        self.assertEqual(o.speed_pendown, o.speed_penup)
        self.assertEqual(o.pen_delay_down, 0)


class FrameRunTest(unittest.TestCase):
    def test_frame_run_leaves_nothing_next_to_the_job_file(self):
        # in the job folder on the NAS an extra .svg would be taken for another job
        d = tempfile.mkdtemp()
        job = os.path.join(d, '0007_Axidraw_logo.svg')
        with open(job, 'w', encoding='utf-8') as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" width="40mm" height="30mm" viewBox="0 0 40 30">'
                    '<path d="M 0 0 L 40 30" fill="none" stroke="black"/></svg>')
        seen = []
        ad = mock.MagicMock()
        ad.errors.code = 0
        ad.plot_setup.side_effect = lambda *a: seen.append(sorted(os.listdir(d)))
        fake = mock.MagicMock()
        fake.axidraw.AxiDraw.return_value = ad
        out = os.path.join(tempfile.mkdtemp(), 'n.svg')
        with mock.patch.dict(sys.modules, {'pyaxidraw': fake}), \
             mock.patch.object(sys, 'argv', ['plot_svg.py', job, '--frame', '--preview', '--keep-normalised', out]):
            self.assertEqual(ps.main(), 0)
        self.assertEqual(seen, [['0007_Axidraw_logo.svg']])


if __name__ == '__main__':
    unittest.main()
