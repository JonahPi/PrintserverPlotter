import os, tempfile, time, unittest
from datetime import datetime

from plotter import svg_to_hpgl as conv
from plotter.controller import TOPIC_STATUS
from plotter.jobqueue import JobNumbers, JobQueue
from plotter.serial_out import DryRunPort
from plotter.textjobs import TextJobs, label_text

SECRET = 'Frau Geheim, Hauptstrasse 7'
SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="74mm" height="52mm" data-pen-frame="74x52"><path d="M 5 5 L 20 5"/></svg>'


class FakeRenderer:
    def __init__(self):
        self.calls, self.error = [], None

    def render(self, text, fmt, size='var', font='hand'):
        self.calls.append((text, fmt))
        self.options = (size, font)
        if self.error:
            raise self.error
        return SVG


def wait_idle(q):
    for _ in range(200):
        if q.cutting_job is None:
            return
        time.sleep(0.02)


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.sent = []
        self.port = DryRunPort(os.path.join(self.d, 'o.txt'))
        self.q = JobQueue(self.d, self.port, device='Axidraw', kind='drawer', numbers=JobNumbers(),
                          convert=lambda p: (p, (50.0, 30.0)), drop='Drop here Axidraw', private_keep_hours=6)
        self.r = FakeRenderer()
        self.t = TextJobs(self.q, self.r, lambda topic, p: self.sent.append((topic, p)), run_async=False,
                          max_waiting=5)

    def send(self, **kw):
        msg = dict(text=SECRET, format='adress', copies=1, req='r1')
        msg.update(kw)
        self.t.on_text(msg)
        return self.sent[-1][1] if self.sent else None

    def files(self, sub):
        return sorted(os.listdir(os.path.join(self.d, sub)))

    # ── accepted ─────────────────────────────────────────────────────────────
    def test_copies_become_separate_jobs_with_generic_names(self):
        reply = self.send(copies=3)
        self.assertEqual(self.sent[-1][0], TOPIC_STATUS)
        self.assertEqual((reply['req'], reply['state'], reply['jobs']), ('r1', 'text_queued', [1, 2, 3]))
        self.assertEqual([w[1] for w in self.q.waiting()], ['Text 1/3', 'Text 2/3', 'Text 3/3'])
        self.assertEqual(self.r.calls, [(SECRET, 'adress')])         # rendered once
        for f in self.files('Waiting'):
            self.assertNotIn('Geheim', f)
            self.assertNotIn('Hauptstrasse', f)

    def test_font_and_size_reach_the_renderer(self):
        self.send()
        self.assertEqual(self.r.options, ('var', 'hand'))             # missing: the defaults
        self.send(font='norm', fontsize=4)
        self.assertEqual(self.r.options, (4, 'norm'))

    def test_unknown_font_or_size_is_rejected(self):
        for kw in (dict(font='arial'), dict(font='arial', fontsize=4), dict(fontsize=7), dict(fontsize='4'),
                   dict(fontsize=True), dict(fontsize=4.0)):
            self.sent.clear()
            self.assertEqual(self.send(**kw)['state'], 'text_rejected', kw)
        self.assertEqual(self.r.calls, [])

    def test_label_fields_are_written_out_by_the_pi(self):
        self.t.on_text({'label_type': 'filament', 'data': {'filament_type': 'PLA 1.75mm', 'opened': '2026-12-11'},
                        'format': 'adress', 'copies': 1, 'req': 'r1'})
        self.assertEqual(self.sent[-1][1]['state'], 'text_queued')
        self.assertEqual(self.r.calls[-1][0], 'PLA 1.75mm\nGeöffnet am: 11.12.2026')

    def test_label_wording(self):
        today = datetime(2026, 12, 11)
        self.assertEqual(label_text('freetext', {'text': ' Hallo\nWelt '}), 'Hallo\nWelt')
        self.assertEqual(label_text('landscape', {'lines': ['A', 'B']}), 'A\nB')
        self.assertEqual(label_text('3d_print', {'member': 'Kim', 'pickup_date': '2026-12-18'}),
                         '3D Print Pickup\nKim\nAbholung am: 18.12.2026')
        self.assertEqual(label_text('material_storage', {'member': 'Kim'}, today).split('\n')[:3],
                         ['Privates Material', 'Kim', 'Wird abgeholt bis zum 01.01.2027'])

    def test_labels_that_cannot_be_plotted(self):
        for args in (('qrcode', {'content': 'x'}), ('freetext', {}), ('freetext', None), ('freetext', {'text': 5}),
                     ('landscape', {'lines': []}), ('filament', {}), ('3d_print', {'member': ''})):
            self.assertIsNone(label_text(*args), args)

    # ── rejected ─────────────────────────────────────────────────────────────
    def test_invalid_requests(self):
        for kw in (dict(text=''), dict(text='   '), dict(format='a4'), dict(copies=0), dict(copies=21),
                   dict(copies=True), dict(copies='2'), dict(text='x' * 601), dict(text=5)):
            self.sent.clear()
            reply = self.send(**kw)
            self.assertEqual((reply['state'], reply['reason']), ('text_rejected', 'Invalid request'), kw)
        self.assertEqual(self.q.waiting(), [])

    def test_no_reply_without_a_request_id(self):
        self.t.on_text({'text': 'x', 'format': 'adress', 'copies': 1})
        self.t.on_text('not a dict')
        self.t.on_text({'text': 'x', 'format': 'adress', 'copies': 1, 'req': 'r' * 65})
        self.assertEqual(self.sent, [])

    def test_renderer_rejection_reaches_the_user(self):
        self.r.error = conv.ConversionError('These characters cannot be drawn: €')
        reply = self.send()
        self.assertEqual((reply['state'], reply['reason']), ('text_rejected', 'These characters cannot be drawn: €'))
        self.assertEqual(self.q.waiting(), [])

    def test_internal_error_is_generic_and_does_not_log_the_text(self):
        self.r.error = RuntimeError('boom ' + SECRET)
        with self.assertLogs('plotter.textjobs', level='DEBUG') as cm:
            reply = self.send()
        self.assertEqual(reply['reason'], 'Internal error')
        self.assertNotIn('Geheim', ' '.join(cm.output))
        self.assertNotIn('Geheim', str(reply))

    def test_limit_of_waiting_text_jobs(self):
        self.send(copies=4)
        self.sent.clear()
        reply = self.send(copies=2)                                   # 4 + 2 > 5
        self.assertEqual((reply['state'], reply['reason']), ('text_rejected', 'Too many text jobs are waiting'))
        self.assertEqual(len(self.q.waiting()), 4)

    def test_only_one_text_is_rendered_at_a_time(self):
        self.t._busy.acquire()
        reply = self.send()
        self.assertEqual((reply['state'], reply['reason']), ('text_rejected', 'busy'))
        self.t._busy.release()
        self.assertEqual(self.send()['state'], 'text_queued')

    def test_the_log_never_holds_the_text(self):
        with self.assertLogs('plotter', level='DEBUG') as cm:
            self.send(copies=2)
        self.assertNotIn('Geheim', ' '.join(cm.output))

    # ── nothing is left behind ───────────────────────────────────────────────
    def test_file_is_deleted_after_a_finished_copy(self):
        self.send()
        self.assertTrue(self.q.release(1))
        wait_idle(self.q)
        self.assertEqual(self.files('Waiting'), [])
        self.assertEqual(self.files('Cutting'), [])
        self.assertEqual(self.files('Done'), [])                      # no copy of the text anywhere

    def test_cancelled_copy_keeps_only_the_reason(self):
        self.send(copies=2)
        self.assertTrue(self.q.cancel(1))
        self.assertEqual(self.files('Failed'), ['0001_Axidraw_text~1of2.svg.reason.txt'])
        self.assertEqual(len(self.q.waiting()), 1)

    def test_failed_copy_keeps_only_the_reason_and_shows_a_generic_name(self):
        class Broken:
            def send(self, *a, **k): raise RuntimeError('pen failed')
            def abort(self): pass
        self.q.port = Broken()
        self.send()
        self.q.release(1)
        wait_idle(self.q)
        self.assertEqual([f for f in self.files('Failed') if not f.endswith('.reason.txt')], [])
        self.assertEqual(self.q.last_error[0], 'Text 1/1')

    def test_restart_during_a_copy_deletes_the_text(self):
        self.send()
        os_move = os.path.join(self.d, 'Waiting', self.files('Waiting')[0])
        os.replace(os_move, os.path.join(self.d, 'Cutting', os.path.basename(os_move)))
        JobQueue(self.d, self.port, device='Axidraw', kind='drawer', numbers=JobNumbers(),
                 convert=lambda p: (p, (50.0, 30.0)), drop='Drop here Axidraw')
        self.assertEqual([f for f in self.files('Failed') if not f.endswith('.reason.txt')], [])

    def test_waiting_text_expires(self):
        self.send(copies=2)
        later = time.time() + 7 * 3600
        self.q.last_error = None
        self.q.cleanup(now=later)
        self.assertEqual(self.q.waiting(), [])
        self.assertEqual(self.files('Waiting'), [])
        self.assertIsNone(self.q.last_error)                          # expiry is not shown as an error

    def test_text_jobs_do_not_touch_normal_files(self):
        self.send()
        with open(os.path.join(self.d, 'Waiting', '0009_Axidraw_logo.svg'), 'w') as f:
            f.write(SVG)
        self.q.cleanup(now=time.time() + 7 * 3600)
        self.assertEqual(self.files('Waiting'), ['0009_Axidraw_logo.svg'])


if __name__ == '__main__':
    unittest.main()
