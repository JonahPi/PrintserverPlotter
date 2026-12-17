import os, tempfile, time, unittest
from plotter.controller import PlotController, TOPIC_STATUS
from plotter.jobqueue import JobQueue, DROP, WAITING, CUTTING
from plotter.serial_out import DryRunPort

SQ = '<svg xmlns="http://www.w3.org/2000/svg" width="10mm" height="10mm" viewBox="0 0 10 10"><rect width="10" height="10"/></svg>'


class Clock:
    t = 1000.0
    def __call__(self): return self.t


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.sent, self.clock = [], Clock()
        self.q = JobQueue(self.d, DryRunPort(os.path.join(self.d, 'o.hpgl')), stable_seconds=2)
        self.c = PlotController(self.q, lambda t, p: self.sent.append((t, p)), 'https://x/', clock=self.clock)
        self.q.on_result = self.c.on_result

    def add(self, name='a.svg'):
        open(os.path.join(self.d, DROP, name), 'w').write(SQ)
        t = time.time(); self.q.scan(t); self.q.scan(t + 5)

    def msg(self, **kw):
        base = dict(job=1, key=self.c._key, action='start', req='r1'); base.update(kw)
        self.c.on_release(base); return self.sent[-1][1]

    def wait_idle(self):
        for _ in range(100):
            if self.q.cutting_job is None: return
            time.sleep(0.02)

    def test_pen_plotter_alone_still_links_to_its_own_page(self):
        from plotter import screens
        self.q.device, self.q.kind = 'Axidraw', 'drawer'     # the cutter did not start: no group
        self.add()
        urls = []
        real = screens.release_url
        screens.release_url = lambda *a: urls.append(real(*a)) or urls[-1]
        try:
            self.assertEqual(self.c.render()[0][0], 'wait')
        finally:
            screens.release_url = real
        self.assertIn('&dev=axidraw', urls[0])

    def test_cutter_alone_has_no_device_in_its_link(self):
        from plotter import screens
        self.add()
        urls = []
        real = screens.release_url
        screens.release_url = lambda *a: urls.append(real(*a)) or urls[-1]
        try:
            self.c.render()
        finally:
            screens.release_url = real
        self.assertNotIn('dev=', urls[0])

    def test_wrong_and_missing_key_rejected(self):
        self.add(); self.c.render()
        self.assertEqual(self.msg(key='nope')['state'], 'rejected')
        self.assertEqual(self.msg(key=None)['state'], 'rejected')
        self.assertEqual(len(self.q.waiting()), 1)

    def test_no_key_before_qr_shown(self):
        self.add()                                   # render() never called -> no key exists
        self.assertEqual(self.msg(key='abc')['state'], 'rejected')

    def test_start_is_single_use_and_replies_with_req(self):
        self.add(); self.c.render()
        key = self.c._key
        r = self.msg(req='abc')
        self.assertEqual((r['state'], r['req'], r['job']), ('released', 'abc', 1))
        self.wait_idle()
        self.assertEqual(self.msg(key=key, req='again')['state'], 'rejected')   # replay

    def test_key_expires_after_5_minutes(self):
        self.add(); self.c.render()
        key = self.c._key
        self.clock.t += 301
        self.assertEqual(self.msg(key=key)['state'], 'rejected')
        sig1 = self.c.render()[0]                    # new key is drawn
        self.assertNotEqual(self.c._key, key)

    def test_key_only_valid_for_head_job(self):
        self.add('a.svg'); self.add('b.svg'); self.c.render()
        self.assertEqual(self.msg(job=2)['state'], 'rejected')

    def test_cancel(self):
        self.add(); self.c.render()
        self.assertEqual(self.msg(action='cancel')['state'], 'cancelled')
        self.assertEqual(self.q.waiting(), [])

    def test_malformed_ignored(self):
        self.c.on_release({'job': 'x'}); self.c.on_release({}); self.c.on_release({'job': True, 'action': 'start', 'req': 'r', 'key': 'k'})
        self.assertEqual(self.sent, [])

    def test_result_published_without_names(self):
        self.add(); self.c.render(); self.msg()
        self.wait_idle()
        res = [p for t, p in self.sent if p.get('state') == 'done']
        self.assertEqual(res, [{'job': 1, 'state': 'done'}])

    def test_render_states(self):
        self.assertEqual(self.c.render()[0], ('ready',))
        self.add()
        self.assertEqual(self.c.render()[0][0], 'wait')
        self.c.connected = False
        self.assertEqual(self.c.render()[0], ('noconn',))

    def test_error_shown_then_expires(self):
        open(os.path.join(self.d, DROP, 't.svg'), 'w').write('<svg xmlns="http://www.w3.org/2000/svg"><text>x</text></svg>')
        t = time.time(); self.q.scan(t); self.q.scan(t + 5)
        self.q.last_error = (self.q.last_error[0], self.q.last_error[1], self.clock())
        self.assertEqual(self.c.render()[0][0], 'err')
        self.clock.t += 31
        self.assertEqual(self.c.render()[0], ('ready',))


if __name__ == '__main__':
    unittest.main()
