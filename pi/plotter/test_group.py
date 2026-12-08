import os, tempfile, time, unittest
from plotter.controller import PlotController, TOPIC_STATUS
from plotter.group import QueueGroup
from plotter.jobqueue import JobQueue, JobNumbers, DROP, WAITING
from plotter.serial_out import DryRunPort
from plotter import svg_to_hpgl as conv

SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="50mm" height="30mm" viewBox="0 0 50 30"><rect width="50" height="30"/></svg>'


def drop(q, name, text=SVG):
    with open(os.path.join(q.root, DROP, name), 'w') as f:
        f.write(text)


def pick_up(q, t=1000.0):
    q.scan(now=t)
    q.scan(now=t + 10)


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        n = JobNumbers()
        self.vinyl = JobQueue(os.path.join(self.d, 'v'), DryRunPort(os.path.join(self.d, 'v.hpgl')),
                              stable_seconds=2, device='Vinyl', kind='cutter', numbers=n)
        self.pen_port = DryRunPort(os.path.join(self.d, 'p.txt'))
        self.pen = JobQueue(os.path.join(self.d, 'p'), self.pen_port, stable_seconds=2, device='AxiDraw',
                            kind='drawer', numbers=n, convert=lambda path: (path, (50.0, 30.0)))
        self.g = QueueGroup([self.vinyl, self.pen])
        self.published = []
        self.ctl = PlotController(self.g, lambda t, p: self.published.append((t, p)), 'https://app/')

    def test_job_numbers_are_shared(self):
        drop(self.vinyl, 'a.svg'); drop(self.pen, 'b.svg')
        pick_up(self.vinyl); pick_up(self.pen)
        self.assertEqual([w[0] for w in self.g.waiting()], [1, 2])
        self.assertEqual(self.g.device_of(1), 'Vinyl')
        self.assertEqual(self.g.device_of(2), 'AxiDraw')

    def test_numbers_continue_after_restart(self):
        drop(self.pen, 'b.svg'); pick_up(self.pen)
        n = JobNumbers()
        JobQueue(self.vinyl.root, DryRunPort(os.path.join(self.d, 'x')), numbers=n)
        JobQueue(self.pen.root, DryRunPort(os.path.join(self.d, 'y')), numbers=n, convert=lambda p: (p, (1, 1)))
        self.assertEqual(n.take(), 2)

    def test_oldest_job_first_and_one_qr(self):
        drop(self.pen, 'first.svg'); pick_up(self.pen, 1000.0)
        drop(self.vinyl, 'second.svg'); pick_up(self.vinyl, 2000.0)
        from plotter import screens
        seen = {}
        orig = screens.make_waiting
        screens.make_waiting = lambda job, name, size, others, url, device='': (
            seen.update(job=job, url=url, device=device, others=others) or orig(job, name, size, others, url, device))
        try:
            sig, img = self.ctl.render()
        finally:
            screens.make_waiting = orig
        self.assertEqual(sig[:2], ('wait', 1))              # the oldest job, for the AxiDraw
        self.assertEqual((seen['device'], seen['others']), ('AxiDraw', 1))
        self.assertIn('&dev=axidraw', seen['url'])

    def test_release_goes_to_the_owning_queue(self):
        drop(self.pen, 'b.svg'); pick_up(self.pen)
        self.assertTrue(self.g.release(1))
        for _ in range(100):
            if self.g.cutting_job is None:
                break
            time.sleep(0.05)
        self.assertEqual(os.listdir(os.path.join(self.pen.root, 'Done'))[0], '0001_b.svg')
        self.assertTrue(os.path.exists(os.path.join(self.d, 'p.txt')))
        self.assertFalse(os.path.exists(os.path.join(self.d, 'v.hpgl')))

    def test_only_one_job_at_a_time(self):
        class Slow:
            def send(self, payload, should_stop=lambda: False, on_progress=lambda f: None):
                while not should_stop(): time.sleep(0.02)
                return False
            def abort(self): pass
        self.pen.port = Slow()
        drop(self.pen, 'b.svg'); drop(self.vinyl, 'a.svg')
        pick_up(self.pen); pick_up(self.vinyl)
        self.assertTrue(self.g.release(1))
        self.assertEqual(self.g.cutting_kind, 'drawer')
        self.assertFalse(self.g.release(2))                      # vinyl job must wait
        os.remove(os.path.join(self.pen.root, 'Cutting', '0001_b.svg'))
        for _ in range(100):
            if self.g.cutting_job is None:
                break
            time.sleep(0.05)
        self.assertTrue(self.g.release(2))

    def test_drawing_shows_no_offline_screen(self):
        class Slow:
            def send(self, payload, should_stop=lambda: False, on_progress=lambda f: None):
                while not should_stop(): time.sleep(0.02)
                return False
            def abort(self): pass
        self.pen.port = Slow()
        t = [5000.0]
        self.ctl.clock = lambda: t[0]
        drop(self.pen, 'b.svg'); pick_up(self.pen)
        self.g.release(1)
        self.ctl.render(); t[0] += 60                            # longer than the 6 s "offline" delay
        sig, _ = self.ctl.render()
        self.assertEqual(sig[0], 'cut')
        os.remove(os.path.join(self.pen.root, 'Cutting', '0001_b.svg'))
        for _ in range(100):
            if self.g.cutting_job is None: break
            time.sleep(0.05)

    def test_cancel_goes_to_the_owning_queue(self):
        drop(self.pen, 'b.svg'); pick_up(self.pen)
        self.assertTrue(self.g.cancel(1))
        self.assertEqual(self.g.waiting(), [])
        self.assertTrue(os.path.exists(os.path.join(self.pen.root, 'Failed', '0001_b.svg.reason.txt')))

    def test_rejected_file_goes_to_failed_with_reason(self):
        def reject(path):
            raise conv.ConversionError('Convert text to paths')
        self.pen.convert = reject
        drop(self.pen, 'b.svg'); pick_up(self.pen)
        self.assertEqual(self.g.waiting(), [])
        self.assertEqual(self.g.last_error[1], 'Convert text to paths')


if __name__ == '__main__':
    unittest.main()
