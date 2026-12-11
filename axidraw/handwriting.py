#!/usr/bin/env python3
"""Text to a single-line handwriting drawing (SVG paths) for the AxiDraw.

Runs in the AxiDraw virtual environment (it needs the `hershey-fonts` package), so the label
printer's own Python stays untouched.

    handwriting.py --format adress [--font hand|norm] [--size var|4] [--out FILE.svg] < text.txt

The text is read from stdin and is never logged. The SVG has the size of the chosen format and the
root attribute data-pen-frame, so plot_svg.py puts the field's top-left corner at the pen position.
Exit codes: 0 written, 2 rejected (reason on stdout, meant for the user).

Fonts: `hand` is the Hershey script `cursive`; `norm` is NormStroke (ISO 3098 type B, CC0, fonts/NormStroke.svg).

Hershey fonts have no umlauts or accents. They are composed here from the base letter plus dots or
strokes; a sharp s becomes "ss" (also the Swiss spelling).
"""
import argparse
import os
import sys
import unicodedata
import xml.etree.ElementTree as ET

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
    HYPHEN = HYPHEN_SCALE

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
            if ch == '-' and self.HYPHEN != 1.0:
                adv, strokes = base
                cx = adv / 2.0
                strokes = [[(cx + (x - cx) * self.HYPHEN, y) for x, y in s] for s in strokes]
                return adv * (0.5 + self.HYPHEN / 2.0), strokes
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


class NormGlyphs(Glyphs):
    """NormStroke (ISO 3098 type B): an SVG font read from fonts/NormStroke.svg.

    The font has 1000 units per em, y pointing up, baseline at y = 40 and capitals up to y = 760. Everything is
    converted to the units of the Hershey layout (capitals 21 units high, baseline at y = 9, y pointing down),
    so layout() and the SVG output stay as they are. Arcs are flattened into short lines."""
    HYPHEN = 1.0                                   # the font's hyphen is already short
    PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fonts', 'NormStroke.svg')
    CAP, BASE = 720.0, 40.0                        # font units: cap height and baseline
    ARC_STEPS = 12

    def __init__(self, font_name='norm'):
        self._k = CAP_UNITS / self.CAP
        self._d = {}                               # char -> (advance in font units, path data)
        for g in ET.parse(self.PATH).getroot().iter('{http://www.w3.org/2000/svg}glyph'):
            ch = g.get('unicode')
            if ch is not None and len(ch) == 1:
                self._d[ch] = (float(g.get('horiz-adv-x', 480)), g.get('d') or '')
        # The font's own "ü" is a tilde-like glyph (a defect in NormStroke 1.0). Build it like its "ä":
        # the letter u plus two short vertical dots.
        if 'u' in self._d:
            self._d['ü'] = (self._d['u'][0], self._d['u'][1] + ' M 160,760 L 160,720 M 400,760 L 400,720')
        self._cache = {}

    def _raw(self, ch):
        if ch not in self._d:
            return None
        adv, d = self._d[ch]
        return adv * self._k, [[(x * self._k, 9.0 - (y - self.BASE) * self._k) for x, y in stroke]
                               for stroke in self._strokes(d)]

    def _strokes(self, d):
        """Path data (M, L, A only) -> list of polylines in font units, y up."""
        if not d:
            return []
        from svgelements import Path, Move, Arc, Close
        strokes, cur = [], []
        for seg in Path(d):
            if isinstance(seg, Move):
                if len(cur) > 1:
                    strokes.append(cur)
                cur = [(seg.end.x, seg.end.y)]
            elif isinstance(seg, Close):
                if cur and (seg.end.x, seg.end.y) != cur[-1]:
                    cur.append((seg.end.x, seg.end.y))
            else:
                n = self.ARC_STEPS if isinstance(seg, Arc) else 1
                for i in range(1, n + 1):
                    p = seg.point(i / n)
                    cur.append((p.x, p.y))
        if len(cur) > 1:
            strokes.append(cur)
        return strokes


# Per font: glyph class, the Hershey name, descender and line distance (in layout units), the side bearing
# of the first letter (removed, so the text starts exactly at the margin) and whether the first line's real
# top (accents on capitals) is counted.
FONTS = {
    'hand': dict(cls=Glyphs, name=FONT, desc=DESC_UNITS, pitch=PITCH_UNITS, lead=0.0, real_top=False),
    'norm': dict(cls=NormGlyphs, name='norm', desc=7.0, pitch=36.0, lead=120.0 * CAP_UNITS / 720.0, real_top=True),
}


def font_config(font_name):
    """'hand' and 'norm' are the two fonts; any other name is a Hershey font (as before)."""
    return FONTS.get(font_name) or dict(FONTS['hand'], name=font_name)


def _top_units(glyphs, line):
    """Highest point of the line above the baseline, in layout units."""
    tops = [9.0 - min(y for s in glyphs.get(c)[1] for _, y in s) for c in line if glyphs.get(c)[1]]
    return max(tops) if tops else 0.0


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


def layout(text, fmt, font_name=FONT, cap_mm=None):
    """Return (polylines in mm, (field_w, field_h)). Raises Rejected.
    cap_mm=None: the largest size that fits. A number: exactly that capital height, rejected if it does not fit."""
    if fmt not in FORMATS:
        raise Rejected(f'Unknown format "{fmt}".')
    fw, fh = FORMATS[fmt]
    lines = _prepare(text)
    if not lines:
        raise Rejected('No text.')
    if sum(len(ln) for ln in lines) > MAX_CHARS or len(lines) > MAX_LINES:
        raise Rejected(f'Too much text (at most {MAX_LINES} lines and {MAX_CHARS} characters).')
    cfg = font_config(font_name)
    glyphs = cfg['cls'](cfg['name'])
    bad = sorted({c for ln in lines for c in ln if glyphs.get(c) is None})
    if bad:
        raise Rejected('These characters cannot be drawn: ' + ' '.join(bad))

    avail_w, avail_h = fw - 2 * MARGIN_MM, fh - 2 * MARGIN_MM
    def ascent(wrapped):
        return max(CAP_UNITS, _top_units(glyphs, wrapped[0])) if cfg['real_top'] else CAP_UNITS

    def fits(size):
        wrapped = _wrap(glyphs, lines, (avail_w + cfg['lead'] * size) / size)
        if wrapped is not None and (ascent(wrapped) + cfg['desc'] + (len(wrapped) - 1) * cfg['pitch']) * size <= avail_h:
            return wrapped
        return None

    if cap_mm is None:
        s = SIZE_MAX
        while s >= SIZE_MIN - 1e-9:
            wrapped = fits(s)
            if wrapped is not None:
                break
            s *= 0.97
        else:
            raise Rejected('The text does not fit into the format. Use fewer or shorter lines or a bigger format.')
    else:
        s = cap_mm / CAP_UNITS
        wrapped = fits(s)
        if wrapped is None:
            raise Rejected(f'The text does not fit at {cap_mm:g} mm. Choose a smaller font size or var.')

    polylines = []
    for i, line in enumerate(wrapped):
        x = MARGIN_MM - cfg['lead'] * s
        base_y = MARGIN_MM + ascent(wrapped) * s + i * cfg['pitch'] * s        # y of the baseline of this line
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


def render(text, fmt, font_name=FONT, cap_mm=None):
    polylines, size = layout(text, fmt, font_name, cap_mm)
    return to_svg(polylines, size)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--format', required=True, choices=sorted(FORMATS))
    ap.add_argument('--font', default='hand', help='hand (Hershey cursive) or norm (ISO 3098, NormStroke)')
    ap.add_argument('--size', default='var', help='"var" (largest that fits) or the capital height in mm')
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    try:
        cap_mm = None if args.size == 'var' else float(args.size)
        if cap_mm is not None and not 1.0 <= cap_mm <= 20.0:
            raise ValueError
    except ValueError:
        print('REJECTED: Invalid font size.')
        return 2
    text = sys.stdin.buffer.read().decode('utf-8', errors='replace')
    try:
        svg = render(text, args.format, args.font, cap_mm)
    except Rejected as e:
        print(f'REJECTED: {e}')
        return 2
    with open(args.out, 'w', encoding='utf-8') as f:
        f.write(svg)
    print('OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
