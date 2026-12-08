"""Several device queues behind one release and one QR code.

The controller sees one queue: the oldest waiting job over all devices is shown, and only one
job is cut or drawn at a time. Job numbers are shared (see jobqueue.JobNumbers), so a job number
alone identifies the job and the device it is for.
"""


class QueueGroup:
    def __init__(self, queues):
        self.queues = list(queues)

    # ── what the controller reads ───────────────────────────────────────────
    @property
    def active(self):
        return next((q for q in self.queues if q.cutting_job is not None), None)

    @property
    def cutting_job(self):
        a = self.active
        return a.cutting_job if a else None

    @property
    def progress(self):
        a = self.active
        return a.progress if a else 0.0

    @property
    def cutting_kind(self):
        a = self.active
        return a.kind if a else None

    @property
    def mounted(self):
        return all(q.mounted for q in self.queues)

    @property
    def last_error(self):
        errs = [q.last_error for q in self.queues if q.last_error]
        return max(errs, key=lambda e: e[2]) if errs else None

    @property
    def multi(self):
        return len(self.queues) > 1

    def cutting_name(self):
        a = self.active
        return a.cutting_name() if a else ''

    def waiting(self):
        return sorted((w for q in self.queues for w in q.waiting()), key=lambda w: w[0])

    def device_of(self, job):
        """Device name of a waiting job, '' if the group has only one queue or the job is unknown."""
        if not self.multi:
            return ''
        return next((q.device for q in self.queues if q.has_waiting(job)), '')

    # ── actions ─────────────────────────────────────────────────────────────
    def _owner(self, job):
        return next((q for q in self.queues if q.has_waiting(job)), None)

    def cancel(self, job):
        q = self._owner(job)
        return q.cancel(job) if q else False

    def release(self, job):
        if self.active is not None:                  # one job at a time over all devices
            return False
        q = self._owner(job)
        return q.release(job) if q else False

    def scan(self):
        for q in self.queues:
            q.scan()

    def cleanup(self):
        for q in self.queues:
            q.cleanup()

    # ── callbacks are set on every queue ────────────────────────────────────
    @property
    def on_result(self):
        return self.queues[0].on_result

    @on_result.setter
    def on_result(self, fn):
        for q in self.queues:
            q.on_result = fn

    @property
    def on_change(self):
        return self.queues[0].on_change

    @on_change.setter
    def on_change(self, fn):
        for q in self.queues:
            q.on_change = fn
