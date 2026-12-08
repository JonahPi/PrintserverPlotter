#!/usr/bin/env python3
"""Text to a single-line handwriting drawing (SVG paths) for the AxiDraw.

Runs in the AxiDraw virtual environment (it needs the `hershey-fonts` package), so the label
printer's own Python stays untouched.

    handwriting.py --format adress [--font scripts] [--out FILE.svg] < text.txt

The text is read from stdin and is never logged. The SVG has the size of the chosen format and the
root attribute data-pen-frame, so plot_svg.py puts the field's top-left corner at the pen position.
Exit codes: 0 written, 2 rejected (reason on stdout, meant for the user).

Hershey fonts have no umlauts or accents. They are composed here from the base letter plus dots or
strokes; a sharp s becomes "ss" (also the Swiss spelling).
"""
import argparse
import sys
import unicodedata

# Text field in mm (width, height). The pen sits on its top-left corner.
FORMATS = {
    'postkarte': (148.0, 105.0),      # post card
    'halbe': (148.0, 52.0),           # half a post card
    'adress': (74.0, 52.0),           # quarter of a post card, address label
}
MARGIN_MM = 5.0
FONT = 'cursive'
MAX_LINES = 12
MAX_CHARS = 600
MAX_COPIES = 20

# Font units (Hershey): the baseline is at y = 9, the cap line at y = -12, the lowest descender at y = 21.
CAP_UNITS = 21.0                      # baseline up to cap line
DESC_UNITS = 12.0                     # baseline down to the descender
PITCH_UNITS = 33.0                    # line distance, about 1.6 x the cap height
SIZE_MAX = 0.40                       # mm per font unit: about 8 mm capital letters
SIZE_MIN = 0.12                       # about 2.5 mm capital letters
HYPHEN_SCALE = 0.5                    # the font's hyphen is a long dash; shorten it around its centre

SIMPLE = {'’': "'", '‘': "'", '“': '"', '”': '"', '„': '"', '«': '"', '»': '"', '–': '-', '—': '-',
          ' ': ' ', '\t': ' ', 'ß': 'ss', 'ẞ': 'SS', 'œ': 'oe', 'Œ': 'OE', 'æ': 'ae', 'Æ': 'AE'}
ACCENTS = {'̈': 'diaeresis', '́': 'acute', '̀': 'grave', '̂': 'circumflex',
           '̧': 'cedilla'}


class Rejected(Exception):
    """Message is meant for the user."""


def _prepare(text):
    """Normalise to NFC, replace typographic characters, split into lines."""
    text = unicodedata.normalize('NFC', text.replace('\r\n', '\n').replace('\r', '\n'))
    out = ''.join(SIMPLE.get(c, c) for c in text)
    lines = [ln.rstrip() for ln in out.split('\n')]
    while lines and not lines[-1]:
        lines.pop()
    while lines and not lines[0]:
        lines.pop(0)
    return lines


class Glyphs:
    """Glyph strokes in font units, with composed accents. Origin: left edge of the character cell."""
    def __init__(self, font_name=FONT):
        try:
            from HersheyFonts import HersheyFonts
        except ImportError:
            raise RuntimeError('The package hershey-fonts is not installed in this Python environment.')
        self._font = HersheyFonts()
        self._font.load_default_font(font_name)
        self._cache = {}

    def _raw(self, ch):
        gl = list(self._font.glyphs_for_text(ch))
        if not gl:
            return None
        g = gl[0]
        # raw strokes are centred on x = 0; shift so the cell starts at x = 0
        half = g.char_width / 2.0
        strokes = [[(x + half, y) for x, y in s] for s in g.strokes]
        return g.char_width, strokes

    def get(self, ch):
        """(advance, strokes) or None if the character is not supported."""
        if ch in self._cache:
            return self._cache[ch]
        res = self._build(ch)
        self._cache[ch] = res
        return res

    def _build(self, ch):
        if ch == ' ':
            r = self._raw(' ')
            return (r[0] if r else 14.0), []
        base = self._raw(ch)
        # a real glyph with strokes wins; the font returns empty strokes for characters it lacks
        if base and base[1]:
            if ch == '-':
                adv, strokes = base
                cx = adv / 2.0
                strokes = [[(cx + (x - cx) * HYPHEN_SCALE, y) for x, y in s] for s in strokes]
                return adv * (0.5 + HYPHEN_SCALE / 2.0), strokes
            return base
        decomposed = unicodedata.normalize('NFD', ch)
        if len(decomposed) >= 2 and all(c in ACCENTS for c in decomposed[1:]):
            letter = self._raw(decomposed[0])
            if letter and letter[1]:
                adv, strokes = letter
                strokes = [list(s) for s in strokes]
                for mark in decomposed[1:]:
                    strokes += self._accent(ACCENTS[mark], strokes, adv, decomposed[0].isupper())
                return adv, strokes
        return None

    @staticmethod
    def _accent(kind, strokes, adv, upper):
        xs = [x for s in strokes for x, _ in s]
        ys = [y for s in strokes for _, y in s]
        cx, top, bottom = (min(xs) + max(xs)) / 2.0, min(ys), max(ys)
        gap = 3.0
        if kind == 'diaeresis':
            y = top - gap - 1.0
            return [[(cx - 3.5, y), (cx - 3.5, y + 0.6)], [(cx + 3.5, y), (cx + 3.5, y + 0.6)]]
        if kind == 'acute':
            return [[(cx - 1.5, top - gap), (cx + 2.5, top - gap - 4.5)]]
        if kind == 'grave':
            return [[(cx + 1.5, top - gap), (cx - 2.5, top - gap - 4.5)]]
        if kind == 'circumflex':
            return [[(cx - 3.0, top - gap - 1.5), (cx, top - gap - 4.5), (cx + 3.0, top - gap - 1.5)]]
        if kind == 'cedilla':
            return [[(cx - 1.0, bottom), (cx - 1.0, bottom + 2.5), (cx - 3.0, bottom + 4.5)]]
        return []


def _width(glyphs, line):
    return sum(glyphs.get(c)[0] for c in line)


def _wrap(glyphs, lines, max_units):
    """Break lines that are too wide at spaces. Returns None if a single word is too wide."""
    out = []
    for line in lines:
        if _width(glyphs, line) <= max_units:
            out.append(line)
            continue
        cur = ''
        for word in line.split(' '):
            trial = (cur + ' ' + word) if cur else word
            if _width(glyphs, trial) <= max_units:
                cur = trial
            else:
                if not cur or _width(glyphs, word) > max_units:
                    return None
                out.append(cur)
                cur = word
        out.append(cur)
    return out


def layout(text, fmt, font_name=FONT):
    """Return (polylines in mm, (field_w, field_h)). Raises Rejected."""
    if fmt not in FORMATS:
        raise Rejected(f'Unknown format "{fmt}".')
    fw, fh = FORMATS[fmt]
    lines = _prepare(text)
    if not lines:
        raise Rejected('No text.')
    if sum(len(ln) for ln in lines) > MAX_CHARS or len(lines) > MAX_LINES:
        raise Rejected(f'Too much text (at most {MAX_LINES} lines and {MAX_CHARS} characters).')
    glyphs = Glyphs(font_name)
    bad = sorted({c for ln in lines for c in ln if glyphs.get(c) is None})
    if bad:
        raise Rejected('These characters cannot be drawn: ' + ' '.join(bad))

    avail_w, avail_h = fw - 2 * MARGIN_MM, fh - 2 * MARGIN_MM
    s = SIZE_MAX
    while s >= SIZE_MIN - 1e-9:
        wrapped = _wrap(glyphs, lines, avail_w / s)
        if wrapped is not None:
            height = (CAP_UNITS + DESC_UNITS + (len(wrapped) - 1) * PITCH_UNITS) * s
            if height <= avail_h:
                break
        s *= 0.97
    else:
        raise Rejected('The text does not fit into the format. Use fewer or shorter lines or a bigger format.')

    polylines = []
    for i, line in enumerate(wrapped):
        x = MARGIN_MM
        base_y = MARGIN_MM + CAP_UNITS * s + i * PITCH_UNITS * s        # y of the baseline of this line
        for c in line:
            adv, strokes = glyphs.get(c)
            for stroke in strokes:
                # font y: baseline at 9, down is positive -> relative to the baseline, then to mm
                polylines.append([(x + px * s, base_y + (py - 9.0) * s) for px, py in stroke])
            x += adv * s
    return polylines, (fw, fh)


def to_svg(polylines, size_mm):
    fw, fh = size_mm
    paths = '\n'.join(
        '<path d="M ' + ' L '.join(f'{x:.2f} {y:.2f}' for x, y in pl) + '" fill="none" stroke="black" stroke-width="0.2"/>'
        for pl in polylines)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{fw:g}mm" height="{fh:g}mm" '
            f'viewBox="0 0 {fw:g} {fh:g}" data-pen-frame="{fw:g}x{fh:g}">\n{paths}\n</svg>\n')


def render(text, fmt, font_name=FONT):
    polylines, size = layout(text, fmt, font_name)
    return to_svg(polylines, size)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--format', required=True, choices=sorted(FORMATS))
    ap.add_argument('--font', default=FONT)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    text = sys.stdin.buffer.read().decode('utf-8', errors='replace')
    try:
        svg = render(text, args.format, args.font)
    except Rejected as e:
        print(f'REJECTED: {e}')
        return 2
    with open(args.out, 'w', encoding='utf-8') as f:
        f.write(svg)
    print('OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
