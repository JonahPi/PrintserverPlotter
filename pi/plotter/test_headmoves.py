"""Frame ("Rahmen") and knife test square: the head moves while the job stays waiting."""
import os, tempfile, threading, time, unittest

from plotter import svg_to_hpgl as conv
from plotter.controller import PlotController
from plotter.group import QueueGroup
from plotter.jobqueue import JobNumbers, JobQueue, DROP, WAITING

# 40 mm wide (runs along the roll, HPGL X), 30 mm high (runs along the knife, HPGL Y)
SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="40mm" height="30mm" viewBox="0 0 40 30">'
       '<rect width="40" height="30"/></svg>')


class Port:
    """Records what is sent. With `hold`, a send lasts until released or asked to stop (plotter offline)."""
    def __init__(self):
        self.sent, self.frames, self.hold = [], [], None

    def send(self, payload, should_stop=lambda: False, on_progress=lambda f: None):
        while self.hold and not self.hold.is_set():
            if should_stop():
                return False
            time.sleep(0.01)
        self.sent.append(payload)
        return True

    def frame(self, path, should_stop=lambda: False):
        self.frames.append(os.path.basename(path))
        return True

    def abort(self):
        pass


def points(hpgl, pen):
    """All coordinates (X = roll, Y = knife) in mm of the `pen` ('PU' or 'PD') commands."""
    return [(x / 40, y / 40) for cmd in hpgl.split(';') if cmd.startswith(pen)
            for x, y in zip(*[iter(map(int, cmd[2:].split(',')))] * 2)]


def extent(pts):
    """(min X, max X, min Y, max Y)"""
    return (min(x for x, _ in pts), max(x for x, _ in pts), min(y for _, y in pts), max(y for _, y in pts))


def wait(cond):
    for _ in range(300):
        if cond():
            return
        time.sleep(0.01)
    raise AssertionError('timed out')


class Hpgl(unittest.TestCase):
    def test_test_square_is_closed_and_has_its_size(self):
        hpgl = conv.test_square(15, 0)
        self.assertEqual(extent(points(hpgl, 'PD')), (0, 15, 0, 15))
        self.assertTrue(hpgl.startswith('IN;SP1;PU0,0;PD'))
        self.assertTrue(hpgl.endswith('PU0,0;'))
        self.assertNotIn('SP0', hpgl)

    def test_test_square_beside_the_previous_one(self):
        self.assertEqual(extent(points(conv.test_square(15, 20), 'PD')), (0, 15, 20, 35))

    def test_no_square_beyond_the_cutting_height(self):
        with self.assertRaises(conv.ConversionError):
            conv.test_square(15, 1190)

    def test_frame_never_puts_the_blade_down(self):
        hpgl = conv.frame(40, 30, roll_offset_mm=20)
        self.assertNotIn('PD', hpgl)
        self.assertEqual(extent(points(hpgl, 'PU')[:-1]), (20, 60, 0, 30))     # last move: back to the start
        self.assertTrue(hpgl.endswith('PU0,0;'))

    def test_a_cut_ends_10_mm_beyond_the_furthest_cut_along_the_roll(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, 'a.svg')
        with open(path, 'w') as f:
            f.write(SVG)
        for offset in (0, 20):
            hpgl, _ = conv.convert(path, roll_offset_mm=offset)
            self.assertTrue(hpgl.endswith(f'PU{(40 + offset + 10) * 40},0;'), hpgl[-30:])
            self.assertEqual(extent(points(hpgl, 'PD'))[1], 40 + offset)


class HeadMoves(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.port, self.sent = Port(), []
        self.q = JobQueue(self.d, self.port, stable_seconds=2)
        self.c = PlotController(self.q, lambda t, p: self.sent.append(p), 'https://x/')
        self.q.on_result = self.c.on_result

    def add(self, name='a.svg'):
        with open(os.path.join(self.d, DROP, name), 'w') as f:
            f.write(SVG)
        t = time.time(); self.q.scan(t); self.q.scan(t + 5)
        self.c.render()

    def msg(self, action, job=1, key=None):
        before = len(self.sent)
        self.c.on_release({'job': job, 'key': key or self.c._key, 'action': action, 'req': action})
        return self.sent[before]['state']

    def move(self, action):
        """Send frame/testsquare and wait for the final reply."""
        first = self.msg(action)
        wait(lambda: self.q.aux is None and self.sent[-1]['state'] != first)
        return first, self.sent[-1]['state']

    def cut(self, job=1):
        self.c.render()
        self.assertEqual(self.msg('start', job=job), 'released')
        wait(lambda: self.q.cutting_job is None)
        return self.port.sent[-1]

    def test_test_square_keeps_the_job_and_the_key(self):
        self.add()
        key = self.c._key
        self.assertEqual(self.move('testsquare'), ('testing', 'tested'))
        self.assertEqual([w[0] for w in self.q.waiting()], [1])
        self.assertEqual(self.c._key, key)

    def test_squares_lie_in_a_row_along_the_knife_starting_at_the_origin(self):
        self.add()
        for _ in range(3):
            self.move('testsquare')
        self.assertEqual([extent(points(h, 'PD')) for h in self.port.sent],
                         [(0, 15, 0, 15), (0, 15, 20, 35), (0, 15, 40, 55)])
        self.assertTrue(all(h.endswith('PU0,0;') for h in self.port.sent))

    def test_job_starts_20_mm_along_the_roll_after_a_test_square_and_parks_beyond_its_end(self):
        self.add()
        self.move('testsquare')
        hpgl = self.cut()
        self.assertEqual(extent(points(hpgl, 'PD')), (20, 60, 0, 30))
        self.assertTrue(hpgl.endswith(f'PU{(60 + 10) * 40},0;'))

    def test_job_without_test_square_is_shifted_too(self):   # always: Rahmen and the cut must agree
        self.add()
        hpgl = self.cut()
        self.assertEqual(extent(points(hpgl, 'PD')), (20, 60, 0, 30))
        self.assertTrue(hpgl.endswith(f'PU{(60 + 10) * 40},0;'))

    def test_shift_is_used_once_and_the_row_starts_again(self):
        self.add('a.svg'); self.add('b.svg')
        self.move('testsquare'); self.move('testsquare')
        self.assertEqual(extent(points(self.cut(1), 'PD'))[0], 20)
        self.c.render()
        self.assertEqual(self.msg('testsquare', job=2), 'testing')
        wait(lambda: self.q.aux is None and self.sent[-1]['state'] == 'tested')
        self.assertEqual(extent(points(self.port.sent[-1], 'PD')), (0, 15, 0, 15))
        self.assertEqual(extent(points(self.cut(2), 'PD'))[0], 20)

    def test_shift_stays_when_the_tested_job_is_cancelled(self):
        self.add('a.svg'); self.add('b.svg')
        self.move('testsquare')
        self.msg('cancel')
        self.assertEqual(extent(points(self.cut(2), 'PD'))[0], 20)

    def test_frame_shows_where_the_job_will_land(self):
        self.add()
        self.assertEqual(self.move('frame'), ('framing', 'framed'))
        self.assertNotIn('PD', self.port.sent[-1])
        self.assertEqual(extent(points(self.port.sent[-1], 'PU')[:-1]), (20, 60, 0, 30))
        self.move('testsquare')
        self.move('frame')
        self.assertEqual(extent(points(self.port.sent[-1], 'PU')[:-1]), (20, 60, 0, 30))
        self.assertEqual(len(self.q.waiting()), 1)

    def test_wrong_key_moves_nothing(self):
        self.add()
        self.assertEqual(self.msg('testsquare', key='nope'), 'rejected')
        self.assertEqual(self.msg('frame', key='nope'), 'rejected')
        self.assertEqual(self.port.sent, [])

    def test_busy_while_the_head_moves_then_cancel_stops_only_that(self):
        self.add()
        self.port.hold = threading.Event()            # plotter offline
        self.assertEqual(self.msg('testsquare'), 'testing')
        self.assertEqual(self.c.render()[0], ('aux', 1, 'testsquare'))
        for action in ('start', 'frame', 'testsquare'):
            self.assertEqual(self.msg(action), 'busy', action)
        self.assertEqual(self.msg('cancel'), 'stopping')
        wait(lambda: self.q.aux is None and self.sent[-1]['state'] == 'stopped')
        self.assertEqual(len(self.q.waiting()), 1)
        self.assertEqual(self.c.render()[0][0], 'wait')

    def test_stop_works_after_the_key_would_have_expired(self):
        self.add()
        self.port.hold = threading.Event()
        self.msg('testsquare')
        self.c._key_time -= 3600
        self.assertEqual(self.msg('cancel'), 'stopping')
        wait(lambda: self.q.aux is None)

    def test_deleting_the_file_stops_the_head(self):
        self.add()
        self.port.hold = threading.Event()
        self.msg('testsquare')
        waiting = os.path.join(self.d, WAITING)
        os.remove(os.path.join(waiting, os.listdir(waiting)[0]))
        wait(lambda: self.q.aux is None)


class TwoDevices(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.cutter, self.pen, numbers = Port(), Port(), JobNumbers()
        self.h = JobQueue(self.d, self.cutter, device='Helocut', numbers=numbers, drop='H', stable_seconds=2)
        self.a = JobQueue(self.d, self.pen, device='Axidraw', kind='drawer', numbers=numbers, drop='A',
                          convert=lambda p: (p, (74.0, 52.0)), stable_seconds=2)
        self.g = QueueGroup([self.h, self.a])

    def add(self, drop):
        with open(os.path.join(self.d, drop, 'a.svg'), 'w') as f:
            f.write(SVG)
        t = time.time()
        for q in (self.h, self.a):
            q.scan(t); q.scan(t + 5)

    def test_pen_plotter_frames_but_has_no_test_square(self):
        self.add('A')
        self.assertFalse(self.g.run_test_square(1))
        done = []
        self.assertTrue(self.g.run_frame(1, done.append))
        wait(lambda: done == ['ok'])
        self.assertEqual(self.pen.frames, ['0001_Axidraw_a.svg'])
        self.assertEqual(self.cutter.sent, [])
        self.assertEqual(len(self.a.waiting()), 1)

    def test_one_head_at_a_time(self):
        self.add('H'); self.add('A')
        self.cutter.hold = threading.Event()
        self.assertTrue(self.g.run_test_square(1))
        self.assertFalse(self.g.run_frame(2))
        self.assertFalse(self.g.release(2))
        self.g.stop_aux()
        wait(lambda: self.g.aux is None)


if __name__ == '__main__':
    unittest.main()
