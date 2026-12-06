"""Folder-based job queue on the NAS share (FSD F1, F8, F9, F11-F13, F17).

root/
  Drop here/   users copy SVGs here
  Waiting/     checked and converted, waiting for the QR release
  Cutting/     released; deleting the file stops the cut
  Done/ Failed/  results (Failed holds a <file>.reason.txt)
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


class JobQueue:
    def __init__(self, root, port, settings=None, stable_seconds=3, keep_days=7,
                 on_change=lambda: None, on_result=lambda job, state: None):
        self.root, self.port = root, port
        self.settings = settings or conv.Settings()
        self.stable_seconds, self.keep_days, self.on_change = stable_seconds, keep_days, on_change
        self.on_result = on_result          # (job_no, 'done' | 'failed' | 'cancelled')
        self.last_error = None              # (filename, reason, time) of the latest failure
        self.lock = threading.RLock()
        self.progress, self.cutting_job, self.mounted = 0.0, None, True
        self._seen = {}          # path -> (size, mtime, first_stable_time)
        self._dims = {}          # job number -> (w_mm, h_mm)
        for d in (DROP, WAITING, CUTTING, DONE, FAILED):
            os.makedirs(self._p(d), exist_ok=True)
        self._next = 1 + max([int(m.group(1)) for d in (WAITING, CUTTING, DONE, FAILED)
                              for f in os.listdir(self._p(d)) if (m := NAME_RE.match(f))] or [0])
        self._recover()

    def _p(self, *a):
        return os.path.join(self.root, *a)

    # ── F13: never resume a cut after restart ────────────────────────────────
    def _recover(self):
        for f in os.listdir(self._p(CUTTING)):
            self._fail(self._p(CUTTING, f), 'Interrupted by a restart; start it again')
        for f in sorted(os.listdir(self._p(WAITING))):    # re-validate waiting jobs
            m = NAME_RE.match(f)
            if m and f.lower().endswith('.svg'):
                try:
                    self._dims[int(m.group(1))] = conv.convert(self._p(WAITING, f), self.settings)[1]
                except Exception as e:
                    self._fail(self._p(WAITING, f), str(e))

    def _fail(self, path, reason):
        name = os.path.basename(path)
        dst = self._p(FAILED, name)
        if os.path.exists(path):
            shutil.move(path, dst)
        with open(dst + '.reason.txt', 'w', encoding='utf-8') as f:
            f.write(reason + '\n')
        log.warning('Failed: %s: %s', name, reason)
        m = NAME_RE.match(name)
        if reason != 'Cancelled':
            self.last_error = (m.group(2) if m else name, reason, time.time())
        if m:
            self.on_result(int(m.group(1)), 'cancelled' if reason == 'Cancelled' else 'failed')
        self.on_change()

    # ── F1: pick up finished files ───────────────────────────────────────────
    def scan(self, now=None):
        now = time.time() if now is None else now
        try:
            names = [f for f in os.listdir(self._p(DROP)) if not f.startswith(('.', '~', '$'))]
            self.mounted = True
        except OSError:
            self.mounted = False
            return
        for f in sorted(names, key=lambda n: os.path.getmtime(self._p(DROP, n))):
            path = self._p(DROP, f)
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
            n, name = self._next, os.path.basename(path)
            self._next += 1
            dst = f'{n:04d}_{name}'
            if not name.lower().endswith('.svg'):
                shutil.move(path, self._p(FAILED, dst))
                return self._fail(self._p(FAILED, dst), 'Only SVG files can be cut')
            try:
                _, dims = conv.convert(path, self.settings)
            except conv.ConversionError as e:
                shutil.move(path, self._p(FAILED, dst))
                return self._fail(self._p(FAILED, dst), str(e))
            except Exception as e:
                shutil.move(path, self._p(FAILED, dst))
                return self._fail(self._p(FAILED, dst), f'Could not read the file ({e})')
            shutil.move(path, self._p(WAITING, dst))
            self._dims[n] = dims
            log.info('Waiting: job %d %s %.0fx%.0f mm', n, name, *dims)
            self.on_change()

    # ── Queue view ───────────────────────────────────────────────────────────
    def waiting(self):
        """[(job_no, filename, (w_mm, h_mm))] in order of arrival."""
        out = []
        for f in sorted(os.listdir(self._p(WAITING))):
            m = NAME_RE.match(f)
            if m:
                out.append((int(m.group(1)), m.group(2), self._dims.get(int(m.group(1)), (0, 0))))
        return out

    # ── F9: release / cancel ─────────────────────────────────────────────────
    def _file_for(self, job):
        for f in os.listdir(self._p(WAITING)):
            if f.startswith(f'{job:04d}_'):
                return f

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
            if not f or self.cutting_job is not None:
                return False
            shutil.move(self._p(WAITING, f), self._p(CUTTING, f))
            self.cutting_job, self.progress = job, 0.0
        threading.Thread(target=self._cut, args=(f,), daemon=True).start()
        self.on_change()
        return True

    def _cut(self, f):
        path = self._p(CUTTING, f)
        try:
            hpgl, _ = conv.convert(path, self.settings)
            ok = self.port.send(hpgl,
                                should_stop=lambda: not os.path.exists(path),   # F12
                                on_progress=self._progress)
            if ok:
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
        limit = (time.time() if now is None else now) - self.keep_days * 86400
        for d in (DONE, FAILED):
            for f in os.listdir(self._p(d)):
                p = self._p(d, f)
                try:
                    if os.path.getmtime(p) < limit:
                        os.remove(p)
                except OSError:
                    pass
