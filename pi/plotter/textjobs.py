"""Text typed in the app becomes handwriting jobs on the AxiDraw (one job per copy).

MQTT (the text goes over the broker like label content; nothing of it is kept, logged or shown):
  easyplot/text    PWA -> Pi   {"text": "...", "format": "adress", "copies": 3, "req": "<id>"}
  easyplot/status  Pi -> PWA   {"req": "<id>", "state": "text_queued", "jobs": [21, 22, 23]}
                               {"req": "<id>", "state": "text_rejected", "reason": "..."}
                               {"req": "<id>", "state": "text_rejected", "reason": "busy"}

Each copy is its own job with its own release: the QR code and Start confirm, copy by copy, that the
paper was changed and the pen is on the corner of the field. The text is rendered once.
"""
import logging
import threading

from . import svg_to_hpgl as conv
from .controller import TOPIC_STATUS

log = logging.getLogger(__name__)
TOPIC_TEXT = 'easyplot/text'


class TextJobs:
    def __init__(self, queue, renderer, publish, formats=('postkarte', 'halbe', 'adress'),
                 max_chars=600, max_copies=20, max_waiting=20, run_async=True):
        self.q, self.renderer, self.publish = queue, renderer, publish
        self.formats, self.max_chars = tuple(formats), max_chars
        self.max_copies, self.max_waiting, self.run_async = max_copies, max_waiting, run_async
        self._busy = threading.Lock()          # one text is rendered at a time

    def _reply(self, req, state, **extra):
        self.publish(TOPIC_STATUS, {'req': req, 'state': state, **extra})

    def on_text(self, payload):
        """MQTT handler. Returns at once; the rendering runs in a worker thread."""
        if not isinstance(payload, dict):
            return
        text, fmt, copies, req = (payload.get(k) for k in ('text', 'format', 'copies', 'req'))
        if not (isinstance(req, str) and 0 < len(req) <= 64):
            log.warning('Malformed easyplot/text ignored')
            return
        if not (isinstance(text, str) and text.strip() and len(text) <= self.max_chars
                and fmt in self.formats
                and isinstance(copies, int) and not isinstance(copies, bool)
                and 1 <= copies <= self.max_copies):
            return self._reply(req, 'text_rejected', reason='Invalid request')
        if self.q.waiting_text_jobs() + copies > self.max_waiting:
            return self._reply(req, 'text_rejected', reason='Too many text jobs are waiting')
        if not self._busy.acquire(blocking=False):
            return self._reply(req, 'text_rejected', reason='busy')
        if self.run_async:
            threading.Thread(target=self._work, args=(text, fmt, copies, req), daemon=True).start()
        else:
            self._work(text, fmt, copies, req)

    def _work(self, text, fmt, copies, req):
        try:
            svg = self.renderer.render(text, fmt)
            jobs = [self.q.submit_text(svg, f'{i}of{copies}') for i in range(1, copies + 1)]
            log.info('Text jobs queued: %s (%d copies, format %s)', jobs, copies, fmt)   # never the text
            self._reply(req, 'text_queued', jobs=jobs)
        except conv.ConversionError as e:
            self._reply(req, 'text_rejected', reason=str(e))
        except Exception:
            log.error('Text job failed')                  # no traceback: it must not leak the text
            self._reply(req, 'text_rejected', reason='Internal error')
        finally:
            del text
            self._busy.release()
