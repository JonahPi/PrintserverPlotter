import unittest
from plotter import screens as s


class T(unittest.TestCase):
    def test_all_screens_are_200x200_mode1(self):
        url = s.release_url('https://example.org/', 1, 'abcdef123456')
        for img in (s.make_ready(), s.make_waiting(1, 'a' * 80 + '.svg', (1234.5, 999), 12, url),
                    s.make_processing(1, 'x.svg'), s.make_cutting(1, 'x.svg', 1.5),
                    s.make_failed('x.svg', 'word ' * 40), s.make_no_connection()):
            self.assertEqual((img.size, img.mode), ((200, 200), '1'))

    def test_release_url(self):
        self.assertEqual(s.release_url('https://x/', 3, 'k'), 'https://x/?plotter=1&job=3&key=k')

    def test_release_url_with_device(self):
        self.assertEqual(s.release_url('https://x/', 3, 'k', 'AxiDraw'), 'https://x/?plotter=1&job=3&key=k&dev=axidraw')

    def test_two_device_screens_keep_their_size(self):
        for img in (s.make_ready(drawer=True), s.make_waiting(2, 'b.svg', (80, 50), 0, 'https://x/', 'AxiDraw'),
                    s.make_cutting(2, 'b.svg', 0.4, 'Drawing')):
            self.assertEqual((img.size, img.mode), ((200, 200), '1'))
