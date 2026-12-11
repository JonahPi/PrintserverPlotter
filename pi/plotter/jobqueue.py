"""Folder-based job queue on the NAS share (FSD F1, F8, F9, F11-F13, F17).

root/
  Drop here Helocut/   users copy SVGs for the vinyl cutter here
  Drop here Axidraw/   ... or for the pen plotter here (one drop folder per device)
  Waiting/     checked and converted, waiting for the QR release
  Cutting/     released; deleting the file stops the cut
  Done/ Failed/  results (Failed holds a <file>.reason.txt)

Waiting, Cutting, Done and Failed are shared by the devices. A device's files are named
<job>_<Device>_<name>, e.g. 0007_Axidraw_logo.svg, so each queue handles only its own.
"""
import logging
import os
import re
import shutil
import threading
import time

from . import svg_to_hpgl as conv

log = logging.getLogger(__name__)
DROP, WAITING, CUTTING, DONE, FAILED = 'Drop here', 'Waiting', 'Cutting', 'Done', 'Failed'
NAME_RE = re.compile(r'^(\d{4})_(.+)$')
PRIVATE = 'text~'     # name prefix of jobs made from text typed in the app: no content in names, files deleted at the end


class JobNumbers:
    """Job numbers shared by several queues, so a number identifies one job on the display,
    in the QR code and in the app, whichever device it is for."""
    def __init__(self):
        self._next, self._lock = 1, threading.Lock()

    def seed(self, highest):
        with self._lock:
            self._next = max(self._next, highest + 1)

    def take(self):
        with self._lock:
            n, self._next = self._next, self._next + 1
            return n


class JobQueue:
    """One device's queue. `convert(path) -> (payload, (w_mm, h_mm))` checks a file and prepares
    what `port.send(payload, ...)` sends; the default is SVG to HPGL for the vinyl cutter."""
    def __init__(self, root, port, settings=None, stable_seconds=3, keep_days=7,
                 on_change=lambda: None, on_result=lambda job, state: None,
                 convert=None, device='', kind='cutter', numbers=None, drop=DROP, private_keep_hours=6,
                 test_square_mm=15.0, test_gap_mm=5.0):
        self.root, self.port = root, port
        self.settings = settings or conv.Settings()
        self.convert = convert or (lambda path: conv.convert(path, self.settings))
        self.device, self.kind = device, kind      # kind: 'cutter' (needs online) or 'drawer'
        self.drop = drop                           # this device's drop folder
        self.private_keep_hours = private_keep_hours   # waiting text jobs older than this are dropped
        self._tag = f'{device}_' if device else ''  # in front of the file name in the shared folders
        self.numbers = numbers or JobNumbers()
        self.stable_seconds, self.keep_days, self.on_change = stable_seconds, keep_days, on_change
        self.on_result = on_result          # (job_no, 'done' | 'failed' | 'cancelled')
        self.last_error = None              # (filename, reason, time) of the latest failure
        self.lock = threading.RLock()
        self.progress, self.cutting_job, self.mounted = 0.0, None, True
        self._seen = {}          # path -> (size, mtime, first_stable_time)
        self._dims = {}          # job number -> (w_mm, h_mm)
        self.test_square_mm, self.test_gap_mm = test_square_mm, test_gap_mm
        self.test_squares = 0    # cut at the current start point since the last job (cutter only)
        self.aux = None          # (job, 'frame' | 'testsquare') while the head moves for a waiting job
        self._aux_stop = False
        for d in (self.drop, WAITING, CUTTING, DONE, FAILED):
            os.makedirs(self._p(d), exist_ok=True)
        self.numbers.seed(max([int(m.group(1)) for d in (WAITING, CUTTING, DONE, FAILED)
                               for f in os.listdir(self._p(d)) if (m := NAME_RE.match(f))] or [0]))
        self._recover()

    def _p(self, *a):
        return os.path.join(self.root, *a)

    def _mine(self, f):
        """Match of a job file that belongs to this queue, else None. Group 1 job number, 2 name."""
        m = NAME_RE.match(f)
        if m and self._tag:
            if not m.group(2).startswith(self._tag):
                return None
            return re.match(r'^(\d{4})_' + re.escape(self._tag) + '(.+)$', f)
        return m

    @staticmethod
    def _private(name):
        """True for a job made from text typed in the app (name without job number and device)."""
        return name.startswith(PRIVATE)

    @staticmethod
    def _shown(name):
        """Name for the display and the log. Text jobs never show anything but 'Text 2/5'."""
        if not name.startswith(PRIVATE):
            return name
        m = re.match(r'^(\d+)of(\d+)', name[len(PRIVATE):])
        return f'Text {m.group(1)}/{m.group(2)}' if m else 'Text'

    # ── F13: never resume a cut after restart ────────────────────────────────
    def _recover(self):
        for f in os.listdir(self._p(CUTTING)):
            if self._mine(f):
                self._fail(self._p(CUTTING, f), 'Interrupted by a restart; start it again')
        for f in sorted(os.listdir(self._p(WAITING))):    # re-validate waiting jobs
            m = self._mine(f)
            if m and f.lower().endswith('.svg'):
                try:
                    self._dims[int(m.group(1))] = self.convert(self._p(WAITING, f))[1]
                except Exception as e:
                    self._fail(self._p(WAITING, f), str(e))

    def _fail(self, path, reason):
        name = os.path.basename(path)
        dst = self._p(FAILED, name)
        if os.path.exists(path):
            shutil.move(path, dst)
        with open(dst + '.reason.txt', 'w', encoding='utf-8') as f:
            f.write(reason + '\n')
        m = self._mine(name)
        if m and self._private(m.group(2)):
            try:
                os.remove(dst)                    # keep the reason file, never the text
            except OSError:
                pass
        log.warning('Failed: %s: %s', self._shown(m.group(2)) if m else name, reason)
        if reason not in ('Cancelled', 'Expired'):
            self.last_error = (self._shown(m.group(2)) if m else name, reason, time.time())
        if m:
            self.on_result(int(m.group(1)), 'cancelled' if reason == 'Cancelled' else 'failed')
        self.on_change()

    # ── F1: pick up finished files ───────────────────────────────────────────
    def scan(self, now=None):
        now = time.time() if now is None else now
        try:
            names = [f for f in os.listdir(self._p(self.drop)) if not f.startswith(('.', '~', '$'))]
            self.mounted = True
        except OSError:
            self.mounted = False
            return
        for f in sorted(names, key=lambda n: os.path.getmtime(self._p(self.drop, n))):
            path = self._p(self.drop, f)
            try:
                st = os.stat(path)
            except OSError:
                continue
            key = (st.st_size, st.st_mtime)
            prev = self._seen.get(path)
            if not prev or prev[:2] != key:
                self._seen[path] = (*key, now)
                continue
            if now - prev[2] < self.stable_seconds or st.st_size == 0:
                continue
            del self._seen[path]
            self._accept(path)

    def _accept(self, path):
        with self.lock:
            n, name = self.numbers.take(), os.path.basename(path)
            dst = f'{n:04d}_{self._tag}{name}'
            if not name.lower().endswith('.svg'):
                shutil.move(path, self._p(FAILED, dst))
                return self._fail(self._p(FAILED, dst), 'Only SVG files can be cut')
            try:
                _, dims = self.convert(path)
            except conv.ConversionError as e:
                shutil.move(path, self._p(FAILED, dst))
                return self._fail(self._p(FAILED, dst), str(e))
            except Exception as e:
                shutil.move(path, self._p(FAILED, dst))
                return self._fail(self._p(FAILED, dst), f'Could not read the file ({e})')
            shutil.move(path, self._p(WAITING, dst))
            self._dims[n] = dims
            log.info('Waiting: job %d %s %.0fx%.0f mm', n, self._shown(name), *dims)
            self.on_change()

    # ── Queue view ───────────────────────────────────────────────────────────
    def waiting(self):
        """[(job_no, filename, (w_mm, h_mm))] in order of arrival."""
        out = []
        for f in sorted(os.listdir(self._p(WAITING))):
            m = self._mine(f)
            if m:
                out.append((int(m.group(1)), self._shown(m.group(2)), self._dims.get(int(m.group(1)), (0, 0))))
        return out

    # ── F9: release / cancel ─────────────────────────────────────────────────
    def _file_for(self, job):
        for f in os.listdir(self._p(WAITING)):
            if f.startswith(f'{job:04d}_') and self._mine(f):
                return f

    @property
    def cutting_kind(self):
        return self.kind if self.cutting_job is not None else None

    def has_waiting(self, job):
        return self._file_for(job) is not None

    def cutting_name(self):
        """File name (without job number) of the file being cut, or ''."""
        try:
            for f in os.listdir(self._p(CUTTING)):
                m = self._mine(f)
                if m:
                    return self._shown(m.group(2))
        except OSError:
            pass
        return ''

    def waiting_text_jobs(self):
        """Number of text jobs of this queue that are waiting."""
        return sum(1 for f in os.listdir(self._p(WAITING))
                   if (m := self._mine(f)) and self._private(m.group(2)))

    def submit_text(self, svg_text, label):
        """Put a generated SVG (from text typed in the app) into the queue as a waiting job.
        `label` is e.g. '2of5'. Returns the job number; raises ConversionError if the SVG is refused."""
        with self.lock:
            n = self.numbers.take()
            dst = f'{n:04d}_{self._tag}{PRIVATE}{label}.svg'
            path = self._p(WAITING, dst)
            with open(path, 'w', encoding='utf-8') as f:
                f.write(svg_text)
            try:
                _, dims = self.convert(path)
            except Exception:
                os.remove(path)
                raise
            self._dims[n] = dims
            log.info('Waiting: job %d %s %.0fx%.0f mm', n, self._shown(PRIVATE + label), *dims)
        self.on_change()
        return n

    def cancel(self, job):
        with self.lock:
            f = self._file_for(job)
            if f:
                self._fail(self._p(WAITING, f), 'Cancelled')
            return bool(f)

    def release(self, job):
        """Start cutting a waiting job in a background thread. One cut at a time (F8)."""
        with self.lock:
            f = self._file_for(job)
            if not f or self.cutting_job is not None or self.aux is not None:
                return False
            shutil.move(self._p(WAITING, f), self._p(CUTTING, f))
            self.cutting_job, self.progress = job, 0.0
            offset = self._roll_offset()
            self.test_squares = 0                  # the job after this one starts a new count
        threading.Thread(target=self._cut, args=(f, offset), daemon=True).start()
        self.on_change()
        return True

    # ── Frame and test square: the head moves, the job stays waiting ─────────
    def _roll_offset(self):
        """How far along the roll every cut and frame of the vinyl cutter starts: the test square plus a
        gap. Always the same, so that Rahmen shows where the job will really be cut and no test square
        is ever run over."""
        return self.test_square_mm + self.test_gap_mm if self.kind == 'cutter' else 0.0

    def run_frame(self, job, done=lambda state: None):
        """Trace the outline of a waiting job with blade or pen up. False if it cannot start now.
        `done` is called with 'ok', 'stopped' or 'failed'."""
        with self.lock:
            f = self._file_for(job)
            if not f or self.cutting_job is not None or self.aux is not None:
                return False
            path = self._p(WAITING, f)
            if self.kind == 'cutter':
                w, h = self._dims.get(job) or self.convert(path)[1]
                hpgl = conv.frame(w, h, self.settings, self._roll_offset())
                send = lambda stop: self.port.send(hpgl, should_stop=stop)
            else:
                send = lambda stop: self.port.frame(path, should_stop=stop)
            self._start_aux(job, 'frame', path, send, done)
        return True

    def run_test_square(self, job, done=lambda state: None):
        """Cut a small square to check the knife before releasing `job`. Vinyl cutter only."""
        with self.lock:
            f = self._file_for(job)
            if self.kind != 'cutter' or not f or self.cutting_job is not None or self.aux is not None:
                return False
            try:
                # the first square at the origin, each further one beside it along the knife
                hpgl = conv.test_square(self.test_square_mm,
                                        self.test_squares * (self.test_square_mm + self.test_gap_mm),
                                        self.settings)
            except conv.ConversionError as e:
                log.warning('%s', e)
                return False
            self.test_squares += 1                 # counted at once: even a stopped one may leave a mark
            self._start_aux(job, 'testsquare', self._p(WAITING, f),
                            lambda stop: self.port.send(hpgl, should_stop=stop), done)
        return True

    def _start_aux(self, job, action, path, send, done):
        self.aux, self._aux_stop = (job, action), False

        def work():
            state = 'failed'
            try:
                ok = send(lambda: self._aux_stop or not os.path.exists(path))
                state = 'ok' if ok else 'stopped'
            except Exception as e:
                log.error('%s for job %d failed: %s', action, job, e)
            finally:
                with self.lock:
                    self.aux = None
                done(state)
                self.on_change()

        log.info('Job %d: %s', job, action)
        threading.Thread(target=work, daemon=True).start()
        self.on_change()

    def stop_aux(self):
        self._aux_stop = True

    def _cut(self, f, roll_offset=0.0):
        path = self._p(CUTTING, f)
        try:
            if roll_offset:
                payload, _ = conv.convert(path, self.settings, roll_offset_mm=roll_offset)
            else:
                payload, _ = self.convert(path)
            ok = self.port.send(payload,
                                should_stop=lambda: not os.path.exists(path),   # F12
                                on_progress=self._progress)
            if ok:
                if self._private(self._mine(f).group(2)):
                    os.remove(path)               # text jobs leave nothing behind
                else:
                    shutil.move(path, self._p(DONE, f))
                self.on_result(int(NAME_RE.match(f).group(1)), 'done')
            else:
                self._fail(path, 'Stopped')
        except Exception as e:
            if not os.path.exists(path):          # deleted before it started (F12)
                self._fail(path, 'Stopped')
            else:
                log.exception('Cut failed')
                self._fail(path, f'Cut failed ({e})')
        finally:
            with self.lock:
                self.cutting_job = None
            self.on_change()

    def _progress(self, frac):
        self.progress = frac

    # ── F17 ──────────────────────────────────────────────────────────────────
    def cleanup(self, now=None):
        now = time.time() if now is None else now
        old = now - self.private_keep_hours * 3600
        for f in os.listdir(self._p(WAITING)):        # a text nobody started does not stay on the NAS
            m = self._mine(f)
            try:
                if m and self._private(m.group(2)) and os.path.getmtime(self._p(WAITING, f)) < old:
                    self._fail(self._p(WAITING, f), 'Expired')
            except OSError:
                pass
        limit = now - self.keep_days * 86400
        for d in (DONE, FAILED):
            for f in os.listdir(self._p(d)):
                p = self._p(d, f)
                try:
                    if os.path.getmtime(p) < limit:
                        os.remove(p)
                except OSError:
                    pass
