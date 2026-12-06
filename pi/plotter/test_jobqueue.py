import os, tempfile, time, unittest
from plotter.jobqueue import JobQueue, DROP, WAITING, CUTTING, DONE, FAILED
from plotter.serial_out import DryRunPort

SQ = '<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 100 100"><rect width="100" height="100"/></svg>'
TXT = '<svg xmlns="http://www.w3.org/2000/svg" width="10mm" height="10mm"><text>Hi</text></svg>'


class SlowPort:
    """Pretends the plotter is offline until released."""
    def __init__(self): self.gate, self.aborted, self.entered = False, False, False
    def send(self, hpgl, should_stop=lambda: False, on_progress=lambda f: None):
        self.entered = True
        while not self.gate:
            if should_stop(): self.aborted = True; return False
            time.sleep(0.01)
        return True


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.port = DryRunPort(os.path.join(self.d, 'out.hpgl'))
        self.q = JobQueue(self.d, self.port, stable_seconds=2)

    def drop(self, name, body):
        with open(os.path.join(self.d, DROP, name), 'w') as f: f.write(body)

    def ls(self, d): return sorted(os.listdir(os.path.join(self.d, d)))

    def pickup(self):
        t = time.time()
        self.q.scan(t); self.q.scan(t + 5)

    def test_waits_until_stable(self):
        self.drop('a.svg', SQ)
        self.q.scan(time.time())
        self.assertEqual(self.ls(DROP), ['a.svg'])          # not yet: just seen

    def test_accept_and_queue_order(self):
        self.drop('a.svg', SQ); self.pickup()
        self.drop('b.svg', SQ); self.pickup()
        self.assertEqual([w[:2] for w in self.q.waiting()], [(1, 'a.svg'), (2, 'b.svg')])
        self.assertAlmostEqual(self.q.waiting()[0][2][0], 100, 1)

    def test_text_goes_to_failed_with_reason(self):
        self.drop('t.svg', TXT); self.pickup()
        self.assertEqual(self.ls(FAILED), ['0001_t.svg', '0001_t.svg.reason.txt'])
        self.assertIn('Convert text to paths', open(os.path.join(self.d, FAILED, '0001_t.svg.reason.txt')).read())

    def test_non_svg_rejected(self):
        self.drop('x.png', 'x'); self.pickup()
        self.assertIn('0001_x.png.reason.txt', self.ls(FAILED))

    def test_release_cuts_and_finishes(self):
        self.drop('a.svg', SQ); self.pickup()
        self.assertTrue(self.q.release(1))
        for _ in range(100):
            if self.q.cutting_job is None: break
            time.sleep(0.02)
        self.assertEqual(self.ls(DONE), ['0001_a.svg'])
        self.assertTrue(open(os.path.join(self.d, 'out.hpgl')).read().startswith('IN;SP1;'))

    def test_cancel(self):
        self.drop('a.svg', SQ); self.pickup()
        self.assertTrue(self.q.cancel(1))
        self.assertIn('0001_a.svg.reason.txt', self.ls(FAILED))

    def test_one_cut_at_a_time_and_delete_stops(self):
        self.q.port = p = SlowPort()
        self.drop('a.svg', SQ); self.pickup(); self.drop('b.svg', SQ); self.pickup()
        self.assertTrue(self.q.release(1))
        self.assertFalse(self.q.release(2))                  # busy
        for _ in range(100):
            if p.entered: break
            time.sleep(0.02)
        os.remove(os.path.join(self.d, CUTTING, '0001_a.svg'))   # F12
        for _ in range(100):
            if self.q.cutting_job is None: break
            time.sleep(0.02)
        self.assertTrue(p.aborted)
        self.assertEqual(self.ls(WAITING), ['0002_b.svg'])   # second job kept waiting

    def test_restart_fails_cutting_files(self):                # F13
        self.drop('a.svg', SQ); self.pickup()
        os.replace(os.path.join(self.d, WAITING, '0001_a.svg'), os.path.join(self.d, CUTTING, '0001_a.svg'))
        q2 = JobQueue(self.d, self.port)
        self.assertEqual(self.ls(CUTTING), [])
        self.assertIn('0001_a.svg.reason.txt', self.ls(FAILED))
        self.drop('b.svg', SQ); q2.scan(time.time()); q2.scan(time.time() + 5)
        self.assertEqual(q2.waiting()[0][0], 2)              # numbering continues

    def test_cleanup_7_days(self):
        self.drop('a.svg', TXT); self.pickup()
        self.q.cleanup(now=time.time() + 8 * 86400)
        self.assertEqual(self.ls(FAILED), [])


if __name__ == '__main__':
    unittest.main()
