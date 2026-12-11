"""E-paper screens for the plotter (FSD section 3). All images are 200x200, mode '1'."""
import os

import qrcode
from PIL import Image, ImageDraw, ImageFont

W = H = 200
_BOLD = ['/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 'C:/Windows/Fonts/arialbd.ttf']
_REG = ['/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 'C:/Windows/Fonts/arial.ttf']


def _font(size, bold=False):
    for p in (_BOLD if bold else _REG):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _new():
    img = Image.new('1', (W, H), 1)
    return img, ImageDraw.Draw(img)


def _width(d, text, font):
    return d.textlength(text, font=font)


def _ellipsize(d, text, font, maxw):
    if _width(d, text, font) <= maxw:
        return text
    while text and _width(d, text + '…', font) > maxw:
        text = text[:-1]
    return text + '…'


def _wrap(d, text, font, maxw):
    lines, cur = [], ''
    for word in text.replace('\n', ' ').split(' '):
        while _width(d, word, font) > maxw:            # break very long words
            k = len(word)
            while k > 1 and _width(d, word[:k], font) > maxw:
                k -= 1
            if cur:
                lines.append(cur); cur = ''
            lines.append(word[:k]); word = word[k:]
        t = (cur + ' ' + word).strip()
        if _width(d, t, font) <= maxw:
            cur = t
        else:
            lines.append(cur); cur = word
    if cur:
        lines.append(cur)
    return lines


def _center(d, y, text, font):
    d.text(((W - _width(d, text, font)) / 2, y), text, font=font, fill=0)


def _title(d, text):
    _center(d, 6, text, _font(18, True))
    d.line([(10, 30), (W - 10, 30)], fill=0, width=2)


def release_url(base_url, job, key, device=''):
    """Link in the QR code. Opening it never starts the blade; the user taps Start.
    `device` (e.g. 'AxiDraw') lets the app word its messages for that machine."""
    dev = f'&dev={device.lower()}' if device else ''
    return f'{base_url}?plotter=1&job={job}&key={key}{dev}'


NAS_FOLDER = (chr(92) * 2 + 'fablabnas' + chr(92) + 'scratch', '0_Printserver-Plotter')


def make_ready(folder=NAS_FOLDER, drawer=False):
    img, d = _new()
    _title(d, 'Plotter')
    _center(d, 62, 'Ready', _font(30, True))
    f = _font(12)
    _center(d, 112, 'Copy your SVG to:', f)
    for i, line in enumerate(folder):          # two explicit lines, never wrapped mid-name
        _center(d, 134 + i * 16, line + (chr(92) if i == 0 else ''), _font(12))
    if drawer:                                  # two devices: one drop folder each
        _center(d, 168, 'Drop here Helocut', _font(12))
        _center(d, 182, 'Drop here Axidraw', _font(12))
    return img


def make_waiting(job, filename, size_mm, others, url, device=''):
    img, d = _new()
    d.text((4, 1), f'#{job:04d}  {size_mm[0]:.0f} x {size_mm[1]:.0f} mm', font=_font(14, True), fill=0)
    label = f'[{device}] {filename}' if device else filename
    d.text((4, 18), _ellipsize(d, label, _font(12), W - 8), font=_font(12), fill=0)
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=1, border=1)
    qr.add_data(url); qr.make(fit=True)
    n = qr.modules_count + 2
    box = max(1, 150 // n)
    qr.box_size = box
    qimg = qr.make_image(fill_color='black', back_color='white').convert('1')
    img.paste(qimg, ((W - qimg.width) // 2, 36 + (150 - qimg.height) // 2))
    foot = f'Scan, tap Start  (+{others} waiting)' if others else 'Scan with phone, tap Start'
    _center(d, 186, foot, _font(10))
    return img


def make_offline(job, filename):
    img, d = _new()
    _title(d, f'Job #{job:04d}')
    _center(d, 50, 'Set plotter', _font(26, True))
    _center(d, 82, 'to ONLINE', _font(26, True))
    f = _font(12)
    _center(d, 130, _ellipsize(d, filename, f, W - 12), f)
    _center(d, 160, 'Cutting starts then', _font(12))
    return img


def make_moving(job, action):
    """The head moves for a job that is still waiting: frame preview or test square."""
    img, d = _new()
    _title(d, 'Frame' if action == 'frame' else 'Test square')
    _center(d, 50, f'Job #{job:04d}', _font(16, True))
    _center(d, 84, 'Blade/pen up' if action == 'frame' else 'Knife test', _font(20, True))
    _center(d, 132, 'Cutter not moving?', _font(12))
    _center(d, 148, 'Set it to ONLINE', _font(12))
    return img


def make_cutting(job, filename, progress, title='Cutting'):
    img, d = _new()
    _title(d, title)
    f = _font(13)
    _center(d, 44, f'Job #{job:04d}', _font(16, True))
    _center(d, 70, _ellipsize(d, filename, f, W - 12), f)
    d.rectangle([14, 120, W - 14, 146], outline=0, width=2)
    d.rectangle([14, 120, 14 + int((W - 28) * max(0, min(1, progress))), 146], fill=0)
    _center(d, 156, f'{progress * 100:.0f} %', _font(20, True))
    return img


def make_failed(filename, reason):
    img, d = _new()
    _title(d, 'Not cut')
    f = _font(12)
    _center(d, 40, _ellipsize(d, filename, f, W - 12), f)
    rf = _font(16, True)
    for i, line in enumerate(_wrap(d, reason, rf, W - 16)[:6]):
        _center(d, 70 + i * 22, line, rf)
    return img


def make_no_connection():
    img, d = _new()
    _title(d, 'Plotter')
    _center(d, 60, 'No', _font(30, True))
    _center(d, 96, 'connection', _font(30, True))
    _center(d, 150, 'Waiting jobs are kept', _font(12))
    return img
