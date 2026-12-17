"""Release logic and display state for the plotter (FSD F9, F10, F14, F15).

MQTT protocol (no file names or drawings ever go over the broker):
  easyplot/release  PWA -> Pi   {"job": 7, "key": "...", "action": "start"|"cancel"|"frame"|"testsquare",
                                 "req": "<id>"}
  easyplot/status   Pi -> PWA   {"job": 7, "req": "<id>", "state": "released"|"cancelled"|"rejected"|"busy"}
                    frame:      "framing", later "framed" | "stopped" | "failed", same req
                    testsquare: "testing", later "tested" | "stopped" | "failed", same req
                    "frame" and "testsquare" leave the job waiting and the key valid. "cancel" while
                    the head moves for them stops only that ("stopping"); the job stays.
                                {"job": 7, "state": "done"|"failed"|"cancelled"}   (no req)
The app shows a confirmation only after it sees the reply with its own req.
"""
import logging
import secrets
import threading
import time

from . import screens

log = logging.getLogger(__name__)
TOPIC_RELEASE = 'easyplot/release'
TOPIC_STATUS = 'easyplot/status'
ACTIONS = ('start', 'cancel', 'frame', 'testsquare')
ERROR_SHOWN_S = 30


class PlotController:
    def __init__(self, queue, publish, base_url, key_ttl=300, clock=time.time):
        self.q, self.publish, self.base_url = queue, publish, base_url
        self.key_ttl, self.clock = key_ttl, clock
        self.connected = True                 # broker reachable (set by main)
        self._key = self._key_job = self._key_time = None

    # ── Key handling (F10): one key, for the head job, single use, 5 min ─────
    def _new_key(self, job):
        self._key, self._key_job, self._key_time = secrets.token_hex(6), job, self.clock()

    def _key_valid(self, job, key):
        moving = self.q.aux is not None and self.q.aux[0] == job   # a stop must work however long it takes
        return (self._key is not None and job == self._key_job
                and (moving or self.clock() - self._key_time <= self.key_ttl)
                and isinstance(key, str) and secrets.compare_digest(self._key, key))

    def _burn_key(self):
        self._key = self._key_job = self._key_time = None

    # ── MQTT in ───────────────────────────────────────────────────────────────
    def on_release(self, payload):
        job, key, action, req = (payload.get(k) for k in ('job', 'key', 'action', 'req'))
        if not (isinstance(job, int) and not isinstance(job, bool) and action in ACTIONS
                and isinstance(req, str) and len(req) <= 64):
            log.warning('Malformed easyplot/release ignored')
            return
        reply = lambda state: self.publish(TOPIC_STATUS, {'job': job, 'req': req, 'state': state})
        if not self._key_valid(job, key):
            log.warning('easyplot release rejected (job %s)', job)
            return reply('rejected')
        if action == 'cancel':
            if self.q.aux is not None:                 # stop the frame or test square, keep the job
                self.q.stop_aux()
                return reply('stopping')
            ok = self.q.cancel(job)
            self._burn_key()
            return reply('cancelled' if ok else 'rejected')
        if self.q.cutting_job is not None or self.q.aux is not None:
            return reply('busy')                       # key stays valid
        if action != 'start':
            return self._move_head(job, action, reply)
        ok = self.q.release(job)
        self._burn_key()                               # single use
        reply('released' if ok else 'rejected')

    def _move_head(self, job, action, reply):
        """Frame or test square. The key stays valid and its 5 minutes start again afterwards."""
        run, begun, ended = ((self.q.run_frame, 'framing', 'framed') if action == 'frame'
                             else (self.q.run_test_square, 'testing', 'tested'))
        replied = threading.Event()                    # "framed" must never overtake "framing"

        def done(state):
            replied.wait(5)
            if self._key_job == job:
                self._key_time = self.clock()
            reply(ended if state == 'ok' else state)

        self._key_time = self.clock()
        reply(begun if run(job, done) else 'rejected')
        replied.set()

    def on_result(self, job, state):
        self.publish(TOPIC_STATUS, {'job': job, 'state': state})

    # ── Display ───────────────────────────────────────────────────────────────
    def render(self):
        """Return (signature, image or None). None means: show the plotter 'ready' screen
        is not needed (caller decides); the signature changes only when the picture does."""
        now = self.clock()
        q = self.q
        aux = q.aux
        if aux is not None:
            return ('aux', *aux), screens.make_moving(*aux)
        if q.cutting_job is not None:
            job = q.cutting_job
            name = self._cutting_name(job)
            if q.cutting_kind == 'cutter' and q.progress == 0:     # still converting the SVG
                return ('processing', job), screens.make_processing(job, name)
            pct = int(q.progress * 10) * 10
            title = 'Cutting' if q.cutting_kind == 'cutter' else 'Drawing'
            return ('cut', job, pct), screens.make_cutting(job, name, pct / 100, title)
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
            if hasattr(q, 'device_of'):                    # several plotters: the group knows the job's device
                device = q.device_of(job)
            else:                                          # one queue left (the other did not start): the pen
                device = q.device if q.kind == 'drawer' else ''   # plotter still needs its own page in the app
            url = screens.release_url(self.base_url, job, self._key, device)
            return ('wait', job, self._key), screens.make_waiting(job, name, size, len(waiting) - 1, url, device)
        self._burn_key()
        return ('ready',), screens.make_ready(drawer=getattr(q, 'multi', False))

    def _cutting_name(self, job):
        return self.q.cutting_name()
