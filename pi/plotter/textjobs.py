"""Text typed in the app becomes handwriting jobs on the AxiDraw (one job per copy).

MQTT (the text goes over the broker like label content; nothing of it is kept, logged or shown):
  easyplot/text    PWA -> Pi   {"label_type": "filament", "data": {...}, "format": "adress", "copies": 3,
                                "font": "hand"|"norm", "fontsize": "var"|3|4|5|6, "req": "<id>"}
                               The label fields are those of easylabel/data; the Pi writes the lines
                               with the wording of the printed label. {"text": "..."} instead of
                               label_type/data is also accepted. "font" and "fontsize" are optional.
  easyplot/status  Pi -> PWA   {"req": "<id>", "state": "text_queued", "jobs": [21, 22, 23]}
                               {"req": "<id>", "state": "text_rejected", "reason": "..."}
                               {"req": "<id>", "state": "text_rejected", "reason": "busy"}

Each copy is its own job with its own release: the QR code and Start confirm, copy by copy, that the
paper was changed and the pen is on the corner of the field. The text is rendered once.
"""
import logging
import threading
from datetime import datetime, timedelta

from . import svg_to_hpgl as conv
from .controller import TOPIC_STATUS

log = logging.getLogger(__name__)
TOPIC_TEXT = 'easyplot/text'


def _date(iso):
    try:
        return datetime.strptime(iso, '%Y-%m-%d').strftime('%d.%m.%Y')
    except ValueError:
        return iso


def label_text(label_type, data, today=None):
    """The lines to plot for a label, same wording as the printed one (printer.py).
    None if this label cannot be plotted (qrcode) or the data is invalid."""
    if not isinstance(data, dict):
        return None

    def get(key):
        value = data.get(key, '')
        if not isinstance(value, str):
            raise ValueError(key)
        return value.strip()

    try:
        if label_type == 'freetext':
            lines = [get('text')]
        elif label_type == 'landscape':
            lines = data.get('lines')
            if not (isinstance(lines, list) and 1 <= len(lines) <= 4 and all(isinstance(x, str) for x in lines)):
                return None
            lines = [x.strip() for x in lines]
        elif label_type == 'material_storage':
            member = get('member')
            until = (today or datetime.now()) + timedelta(days=21)
            lines = ['Privates Material', member, f'Wird abgeholt bis zum {until:%d.%m.%Y}',
                     'Material wird nach Ablauf der Frist vom Fablab entsorgt'] if member else []
        elif label_type == 'filament':
            kind, opened = get('filament_type'), get('opened')
            lines = [kind, opened and f'Geöffnet am: {_date(opened)}'] if kind else []
        elif label_type == '3d_print':
            member, pickup = get('member'), get('pickup_date')
            lines = ['3D Print Pickup', member, pickup and f'Abholung am: {_date(pickup)}'] if member else []
        else:
            return None
    except ValueError:
        return None
    return '\n'.join(x for x in lines if x) or None


class TextJobs:
    def __init__(self, queue, renderer, publish, formats=('postkarte', 'halbe', 'adress'),
                 max_chars=600, max_copies=20, max_waiting=20, run_async=True,
                 fonts=('hand', 'norm'), font_sizes=(3, 4, 5, 6)):
        self.q, self.renderer, self.publish = queue, renderer, publish
        self.formats, self.max_chars = tuple(formats), max_chars
        self.fonts, self.font_sizes = tuple(fonts), tuple(font_sizes)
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
        if 'label_type' in payload:                    # label fields: the Pi writes the text
            text = label_text(payload['label_type'], payload.get('data'))
        font = payload.get('font', 'hand')
        size = payload.get('fontsize', 'var')
        size_ok = size == 'var' or (type(size) is int and size in self.font_sizes)
        if not (size_ok and font in self.fonts
                and isinstance(text, str) and text.strip() and len(text) <= self.max_chars
                and fmt in self.formats
                and isinstance(copies, int) and not isinstance(copies, bool)
                and 1 <= copies <= self.max_copies):
            return self._reply(req, 'text_rejected', reason='Invalid request')
        if self.q.waiting_text_jobs() + copies > self.max_waiting:
            return self._reply(req, 'text_rejected', reason='Too many text jobs are waiting')
        if not self._busy.acquire(blocking=False):
            return self._reply(req, 'text_rejected', reason='busy')
        if self.run_async:
            threading.Thread(target=self._work, args=(text, fmt, size, font, copies, req), daemon=True).start()
        else:
            self._work(text, fmt, size, font, copies, req)

    def _work(self, text, fmt, size, font, copies, req):
        try:
            svg = self.renderer.render(text, fmt, size, font)
            jobs = [self.q.submit_text(svg, f'{i}of{copies}') for i in range(1, copies + 1)]
            log.info('Text jobs queued: %s (%d copies, format %s, font %s, size %s)',
                     jobs, copies, fmt, font, size)          # never the text
            self._reply(req, 'text_queued', jobs=jobs)
        except conv.ConversionError as e:
            self._reply(req, 'text_rejected', reason=str(e))
        except Exception:
            log.error('Text job failed')                  # no traceback: it must not leak the text
            self._reply(req, 'text_rejected', reason='Internal error')
        finally:
            del text
            self._busy.release()
