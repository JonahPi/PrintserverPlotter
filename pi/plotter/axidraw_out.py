"""AxiDraw output (second device next to the vinyl cutter).

The plot runs as a separate process in its own virtual environment (pyaxidraw and its
libraries stay out of the label printer's Python). `payload` is the path of the SVG; the
script `plot_svg.py` checks, rewrites and plots it, then releases the motors.

Stopping (FSD F12) sends SIGINT; the script then raises the pen and releases the motors.
"""
import logging
import os
import re
import signal
import shutil
import subprocess
import sys
import tempfile
import time

log = logging.getLogger(__name__)
_EST_RE = re.compile(r'Estimated print time:\s*([\d.]+)\s*Seconds')


def load_checker(script_dir):
    """Import plot_svg.py from `script_dir` and return a convert(path) -> (path, (w, h)) function
    for the job queue. It needs svgelements but not pyaxidraw."""
    import importlib.util
    from . import svg_to_hpgl as conv
    spec = importlib.util.spec_from_file_location('axidraw_plot_svg', os.path.join(script_dir, 'plot_svg.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def convert(path):
        try:
            return path, mod.check(path)
        except mod.Rejected as e:
            raise conv.ConversionError(str(e))
    return convert


class HandwritingRenderer:
    """Text to a handwriting SVG: runs axidraw/handwriting.py in the AxiDraw environment.
    The text goes in on stdin and is never logged. Raises ConversionError with a message for the user."""
    def __init__(self, script_dir, python, timeout=90):
        self.script = os.path.join(script_dir, 'handwriting.py')
        self.python, self.timeout = python, timeout

    def render(self, text, fmt, size='var', font='hand'):
        from . import svg_to_hpgl as conv
        tmp = tempfile.mkdtemp(prefix='handwriting-')
        out = os.path.join(tmp, 'text.svg')
        try:
            r = subprocess.run([self.python, '-I', self.script, '--format', fmt, '--font', font,
                                '--size', str(size), '--out', out],
                               input=text.encode('utf-8'), capture_output=True, timeout=self.timeout)
            if r.returncode == 2:
                lines = [ln for ln in r.stdout.decode('utf-8', 'replace').splitlines() if ln.strip()]
                raise conv.ConversionError((lines[-1] if lines else 'Rejected').removeprefix('REJECTED: '))
            if r.returncode != 0:
                log.error('Handwriting renderer failed (exit %s)', r.returncode)    # no output: it may hold text
                raise RuntimeError('handwriting renderer failed')
            with open(out, encoding='utf-8') as f:
                return f.read()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class AxiDrawRunner:
    def __init__(self, script_dir, python, poll=0.2, stop_grace=15):
        self.script = os.path.join(script_dir, 'plot_svg.py')
        self.python, self.poll, self.stop_grace = python, poll, stop_grace
        self._proc = None
        self._tmp_svg = None

    def _cmd(self, path, *extra):
        # the rewritten SVG goes to a temp folder, never next to the job file in the queue
        return [self.python, '-I', self.script, path, '--keep-normalised', self._tmp_svg, *extra]

    def _estimate(self, path):
        """Estimated seconds from a preview run (nothing moves); None if unknown."""
        try:
            r = subprocess.run(self._cmd(path, '--preview'), capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            return None
        m = _EST_RE.search(r.stdout + r.stderr)      # pyaxidraw reports on stderr
        return float(m.group(1)) if m else None

    def frame(self, path, should_stop=lambda: False) -> bool:
        """Trace the outline of the field of `path` with the pen up (nothing is drawn). Same result as send()."""
        return self.send(path, should_stop, extra=('--frame',))

    def send(self, path, should_stop=lambda: False, on_progress=lambda f: None, extra=()) -> bool:
        """Plot `path`. True when finished, False when stopped; raises RuntimeError on failure."""
        tmp = tempfile.mkdtemp(prefix='axidraw-')
        self._tmp_svg = os.path.join(tmp, 'normalised.svg')
        try:
            return self._send(path, should_stop, on_progress, extra)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _send(self, path, should_stop, on_progress, extra=()):
        est = None if extra else self._estimate(path)
        proc = subprocess.Popen(self._cmd(path, *extra), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self._proc, start, stopped = proc, time.time(), False
        on_progress(0.01)                                   # 0 would look like "waiting" on the display
        while proc.poll() is None:
            if should_stop() and not stopped:
                stopped = True
                self._interrupt(proc)
            if est:
                on_progress(max(0.01, min(0.95, (time.time() - start) / est)))
            time.sleep(self.poll)
        out = proc.stdout.read().strip()
        proc.stdout.close()
        self._proc = None
        if stopped:
            return False
        if proc.returncode == 0:
            on_progress(1.0)
            return True
        lines = [ln for ln in out.splitlines() if ln.strip()]
        reason = (lines[-1] if lines else f'exit code {proc.returncode}').removeprefix('REJECTED: ')
        log.error('AxiDraw plot failed (exit %s): %s', proc.returncode, out[-400:])
        raise RuntimeError(reason)

    def _interrupt(self, proc):
        """Ask the script to stop (it lifts the pen and releases the motors); kill after a grace period."""
        if sys.platform == 'win32':                 # the plot only ever runs on the Pi
            proc.terminate()
        else:
            proc.send_signal(signal.SIGINT)
        deadline = time.time() + self.stop_grace
        while proc.poll() is None and time.time() < deadline:
            time.sleep(0.1)
        if proc.poll() is None:
            proc.kill()

    def abort(self):
        if self._proc is not None and self._proc.poll() is None:
            self._interrupt(self._proc)

    def close(self):
        self.abort()
