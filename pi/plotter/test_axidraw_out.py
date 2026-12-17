import os, sys, tempfile, time, unittest
from plotter import svg_to_hpgl as conv
from plotter.axidraw_out import AxiDrawRunner, HandwritingRenderer

FAKE = '''
import sys, time
path, flags = sys.argv[1], sys.argv[2:]
if '--preview' in flags:
    print('Estimated print time: 0.6 Seconds'); sys.exit(0)
mode = open(path).read().strip()
if mode == 'reject':
    print('REJECTED: The file contains text. Convert text to paths.'); sys.exit(2)
if mode == 'slow':
    try:
        time.sleep(30)
    except KeyboardInterrupt:
        print('stopped'); sys.exit(3)
time.sleep(0.6); print('Plotter error code: 0')
'''


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        with open(os.path.join(self.d, 'plot_svg.py'), 'w') as f:
            f.write(FAKE)
        self.r = AxiDrawRunner(self.d, sys.executable, poll=0.05, stop_grace=3)

    def job(self, text):
        p = os.path.join(self.d, 'job.svg')
        with open(p, 'w') as f:
            f.write(text)
        return p

    def test_plots_and_reports_progress(self):
        seen = []
        self.assertTrue(self.r.send(self.job('ok'), on_progress=seen.append))
        self.assertGreater(seen[0], 0)                  # never 0, so no "processing" screen
        self.assertEqual(seen[-1], 1.0)
        self.assertTrue(all(0 < f <= 1 for f in seen))

    def test_no_temp_file_next_to_the_job(self):
        self.r.send(self.job('ok'))
        self.assertEqual(sorted(os.listdir(self.d)), ['job.svg', 'plot_svg.py'])

    def test_failure_raises_with_the_reason(self):
        with self.assertRaisesRegex(RuntimeError, 'Convert text to paths'):
            self.r.send(self.job('reject'))

    def test_stop_ends_the_plot(self):
        t0 = time.time()
        stop = lambda: time.time() - t0 > 0.5
        self.assertFalse(self.r.send(self.job('slow'), should_stop=stop))
        self.assertLess(time.time() - t0, 10)


FAKE_HW = """
import sys
args = sys.argv[1:]
fmt = args[args.index('--format') + 1]
out = args[args.index('--out') + 1]
text = sys.stdin.buffer.read().decode('utf-8')
if text.startswith('reject'):
    print('REJECTED: These characters cannot be drawn: x'); sys.exit(2)
if text.startswith('crash'):
    sys.stderr.write('Traceback ... ' + text); sys.exit(1)
open(out, 'w', encoding='utf-8').write('<svg fmt="%s" n="%d"/>' % (fmt, len(text)))
print('OK')
"""


class H(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        with open(os.path.join(self.d, 'handwriting.py'), 'w') as f:
            f.write(FAKE_HW)
        self.r = HandwritingRenderer(self.d, sys.executable)

    def test_renders_with_the_format_and_the_text_on_stdin(self):
        self.assertEqual(self.r.render('Hällo', 'adress'), '<svg fmt="adress" n="5"/>')

    def test_rejection_becomes_a_conversion_error_with_the_message(self):
        with self.assertRaisesRegex(conv.ConversionError, '^These characters cannot be drawn: x$'):
            self.r.render('reject me', 'adress')

    def test_crash_is_an_error_without_the_output(self):
        with self.assertLogs('plotter.axidraw_out', level='ERROR') as cm:
            with self.assertRaises(RuntimeError) as ctx:
                self.r.render('crash Geheim', 'adress')
        self.assertNotIn('Geheim', ' '.join(cm.output))
        self.assertNotIn('Geheim', str(ctx.exception))

    def test_leaves_no_temp_files(self):
        import glob, tempfile as tf
        before = set(glob.glob(os.path.join(tf.gettempdir(), 'handwriting-*')))
        self.r.render('x', 'adress')
        self.assertEqual(set(glob.glob(os.path.join(tf.gettempdir(), 'handwriting-*'))), before)


if __name__ == '__main__':
    unittest.main()
