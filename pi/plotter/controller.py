"""Release logic and display state for the plotter (FSD F9, F10, F14, F15).

MQTT protocol (no file names or drawings ever go over the broker):
  easyplot/release  PWA -> Pi   {"job": 7, "key": "...", "action": "start"|"cancel", "req": "<id>"}
  easyplot/status   Pi -> PWA   {"job": 7, "req": "<id>", "state": "released"|"cancelled"|"rejected"|"busy"}
                                {"job": 7, "state": "done"|"failed"|"cancelled"}   (no req)
The app shows a confirmation only after it sees the reply with its own req.
"""
import logging
import secrets
import time

from . import screens

log = logging.getLogger(__name__)
TOPIC_RELEASE = 'easyplot/release'
TOPIC_STATUS = 'easyplot/status'
OFFLINE_AFTER_S = 6      # released, but nothing accepted by the plotter for this long
ERROR_SHOWN_S = 30


class PlotController:
    def __init__(self, queue, publish, base_url, key_ttl=300, clock=time.time):
        self.q, self.publish, self.base_url = queue, publish, base_url
        self.key_ttl, self.clock = key_ttl, clock
        self.connected = True                 # broker reachable (set by main)
        self._key = self._key_job = self._key_time = None
        self._cut_started = None

    # ── Key handling (F10): one key, for the head job, single use, 5 min ─────
    def _new_key(self, job):
        self._key, self._key_job, self._key_time = secrets.token_hex(6), job, self.clock()

    def _key_valid(self, job, key):
        return (self._key is not None and job == self._key_job
                and self.clock() - self._key_time <= self.key_ttl
                and isinstance(key, str) and secrets.compare_digest(self._key, key))

    def _burn_key(self):
        self._key = self._key_job = self._key_time = None

    # ── MQTT in ───────────────────────────────────────────────────────────────
    def on_release(self, payload):
        job, key, action, req = (payload.get(k) for k in ('job', 'key', 'action', 'req'))
        if not (isinstance(job, int) and not isinstance(job, bool) and action in ('start', 'cancel')
                and isinstance(req, str) and len(req) <= 64):
            log.warning('Malformed easyplot/release ignored')
            return
        reply = lambda state: self.publish(TOPIC_STATUS, {'job': job, 'req': req, 'state': state})
        if not self._key_valid(job, key):
            log.warning('easyplot release rejected (job %s)', job)
            return reply('rejected')
        if action == 'cancel':
            ok = self.q.cancel(job)
            self._burn_key()
            return reply('cancelled' if ok else 'rejected')
        if self.q.cutting_job is not None:
            return reply('busy')                       # key stays valid
        ok = self.q.release(job)
        self._burn_key()                               # single use
        reply('released' if ok else 'rejected')

    def on_result(self, job, state):
        self.publish(TOPIC_STATUS, {'job': job, 'state': state})

    # ── Display ───────────────────────────────────────────────────────────────
    def render(self):
        """Return (signature, image or None). None means: show the plotter 'ready' screen
        is not needed (caller decides); the signature changes only when the picture does."""
        now = self.clock()
        q = self.q
        if q.cutting_job is not None:
            job = q.cutting_job
            if self._cut_started is None:
                self._cut_started = now
            name = self._cutting_name(job)
            if q.cutting_kind == 'cutter' and q.progress == 0 and now - self._cut_started > OFFLINE_AFTER_S:
                return ('offline', job), screens.make_offline(job, name)
            pct = int(q.progress * 10) * 10
            title = 'Cutting' if q.cutting_kind == 'cutter' else 'Drawing'
            return ('cut', job, pct), screens.make_cutting(job, name, pct / 100, title)
        self._cut_started = None
        if not q.mounted or not self.connected:
            return ('noconn',), screens.make_no_connection()
        err = q.last_error
        if err and now - err[2] < ERROR_SHOWN_S:
            return ('err', err[2]), screens.make_failed(err[0], err[1])
        waiting = q.waiting()
        if waiting:
            job, name, size = waiting[0]
            if self._key_job != job or self.clock() - self._key_time > self.key_ttl:
                self._new_key(job)
            device = q.device_of(job) if hasattr(q, 'device_of') else ''
            url = screens.release_url(self.base_url, job, self._key, device)
            return ('wait', job, self._key), screens.make_waiting(job, name, size, len(waiting) - 1, url, device)
        self._burn_key()
        return ('ready',), screens.make_ready(drawer=getattr(q, 'multi', False))

    def _cutting_name(self, job):
        return self.q.cutting_name()
