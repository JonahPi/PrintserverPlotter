import os, tempfile, time, unittest
from plotter.controller import PlotController, TOPIC_STATUS
from plotter.group import QueueGroup
from plotter.jobqueue import JobQueue, JobNumbers, DROP, WAITING
from plotter.serial_out import DryRunPort
from plotter import svg_to_hpgl as conv

SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="50mm" height="30mm" viewBox="0 0 50 30"><rect width="50" height="30"/></svg>'


def drop(q, name, text=SVG):
    with open(os.path.join(q.root, q.drop, name), 'w') as f:
        f.write(text)


def pick_up(q, t=1000.0):
    q.scan(now=t)
    q.scan(now=t + 10)


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        n = JobNumbers()
        # one shared tree, one drop folder per device
        self.vinyl = JobQueue(self.d, DryRunPort(os.path.join(self.d, 'v.hpgl')), stable_seconds=2,
                              device='Helocut', kind='cutter', numbers=n, drop='Drop here Helocut')
        self.pen_port = DryRunPort(os.path.join(self.d, 'p.txt'))
        self.pen = JobQueue(self.d, self.pen_port, stable_seconds=2, device='Axidraw', kind='drawer',
                            numbers=n, convert=lambda path: (path, (50.0, 30.0)), drop='Drop here Axidraw')
        self.g = QueueGroup([self.vinyl, self.pen])
        self.published = []
        self.ctl = PlotController(self.g, lambda t, p: self.published.append((t, p)), 'https://app/')

    def test_job_numbers_are_shared(self):
        drop(self.vinyl, 'a.svg'); drop(self.pen, 'b.svg')
        pick_up(self.vinyl); pick_up(self.pen)
        self.assertEqual([w[0] for w in self.g.waiting()], [1, 2])
        self.assertEqual(self.g.device_of(1), 'Helocut')
        self.assertEqual(self.g.device_of(2), 'Axidraw')

    def test_numbers_continue_after_restart(self):
        drop(self.pen, 'b.svg'); pick_up(self.pen)
        n = JobNumbers()
        JobQueue(self.d, DryRunPort(os.path.join(self.d, 'x')), numbers=n, device='Helocut', drop='Drop here Helocut')
        JobQueue(self.d, DryRunPort(os.path.join(self.d, 'y')), numbers=n, device='Axidraw',
                 drop='Drop here Axidraw', convert=lambda p: (p, (1, 1)))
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
        self.assertEqual((seen['device'], seen['others']), ('Axidraw', 1))
        self.assertIn('&dev=axidraw', seen['url'])

    def test_release_goes_to_the_owning_queue(self):
        drop(self.pen, 'b.svg'); pick_up(self.pen)
        self.assertTrue(self.g.release(1))
        for _ in range(100):
            if self.g.cutting_job is None:
                break
            time.sleep(0.05)
        self.assertEqual(os.listdir(os.path.join(self.d, 'Done')), ['0001_Axidraw_b.svg'])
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
        os.remove(os.path.join(self.d, 'Cutting', '0001_Axidraw_b.svg'))
        for _ in range(100):
            if self.g.cutting_job is None:
                break
            time.sleep(0.05)
        self.assertTrue(self.g.release(2))

    def test_drawing_shows_no_processing_screen(self):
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
        self.ctl.render(); t[0] += 60                            # the pen plotter never gets the "processing" screen
        sig, _ = self.ctl.render()
        self.assertEqual(sig[0], 'cut')
        os.remove(os.path.join(self.d, 'Cutting', '0001_Axidraw_b.svg'))
        for _ in range(100):
            if self.g.cutting_job is None: break
            time.sleep(0.05)

    def test_cancel_goes_to_the_owning_queue(self):
        drop(self.pen, 'b.svg'); pick_up(self.pen)
        self.assertTrue(self.g.cancel(1))
        self.assertEqual(self.g.waiting(), [])
        self.assertTrue(os.path.exists(os.path.join(self.d, 'Failed', '0001_Axidraw_b.svg.reason.txt')))

    def test_rejected_file_goes_to_failed_with_reason(self):
        def reject(path):
            raise conv.ConversionError('Convert text to paths')
        self.pen.convert = reject
        drop(self.pen, 'b.svg'); pick_up(self.pen)
        self.assertEqual(self.g.waiting(), [])
        self.assertEqual(self.g.last_error[1], 'Convert text to paths')

    def test_each_queue_only_handles_its_own_files(self):
        drop(self.pen, 'b.svg'); drop(self.vinyl, 'a.svg')
        pick_up(self.pen); pick_up(self.vinyl)
        self.assertEqual([w[1] for w in self.pen.waiting()], ['b.svg'])
        self.assertEqual([w[1] for w in self.vinyl.waiting()], ['a.svg'])
        self.assertEqual(sorted(os.listdir(os.path.join(self.d, 'Waiting'))), ['0001_Axidraw_b.svg', '0002_Helocut_a.svg'])
        self.assertFalse(self.vinyl.has_waiting(1))

    def test_restart_only_fails_its_own_cutting_files(self):
        open(os.path.join(self.d, 'Cutting', '0005_Axidraw_x.svg'), 'w').write(SVG)
        n = JobNumbers()
        v = JobQueue(self.d, DryRunPort(os.path.join(self.d, 'x')), numbers=n, device='Helocut', drop='Drop here Helocut')
        self.assertTrue(os.path.exists(os.path.join(self.d, 'Cutting', '0005_Axidraw_x.svg')))
        JobQueue(self.d, DryRunPort(os.path.join(self.d, 'y')), numbers=n, device='Axidraw',
                 drop='Drop here Axidraw', convert=lambda p: (p, (1, 1)))
        self.assertTrue(os.path.exists(os.path.join(self.d, 'Failed', '0005_Axidraw_x.svg')))

    def test_file_name_that_looks_like_a_tag(self):
        drop(self.vinyl, 'Axidraw_logo.svg'); pick_up(self.vinyl)
        self.assertEqual([w[1] for w in self.vinyl.waiting()], ['Axidraw_logo.svg'])
        self.assertEqual(self.pen.waiting(), [])


if __name__ == '__main__':
    unittest.main()
