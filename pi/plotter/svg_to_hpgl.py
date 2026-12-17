"""SVG -> HPGL conversion for the Helocut HSP-1360 (FSD F2-F7).

Axes (measured on the machine, 2026-12-11): HPGL X = the roll movement, any length (the plotter's
sticker calls it the x-axis, X+ like its X+ key); HPGL Y = the knife carriage, at most 1200 mm (the
sticker's y-axis, Y+ moves it to the left).
The drawing's width runs along the roll (X), its height along the knife (Y, limit 1200 mm).
The direction signs (flip_roll / flip_knife) are set by a test cut with an asymmetric shape.
"""
import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from svgelements import SVG, Path, Shape, Move, Close

PX_PER_MM = 96 / 25.4  # F2 fallback: 96 px per inch
REJECT_TAGS = {'text', 'tspan', 'textPath', 'image', 'clipPath', 'mask', 'foreignObject'}
REJECT_MSG = {
    'text': 'Convert text to paths', 'tspan': 'Convert text to paths',
    'textPath': 'Convert text to paths', 'image': 'Images cannot be cut; remove or trace them',
    'clipPath': 'Release clipping masks before saving', 'mask': 'Release masks before saving',
    'foreignObject': 'Unsupported content in file',
}


class ConversionError(Exception):
    """Message is meant for the user (shown in the reason file / display)."""


@dataclass
class Settings:
    units_per_mm: float = 40.0
    knife_scale: float = 1.0       # correction along the knife (HPGL Y)
    roll_scale: float = 1.0        # correction along the roll (HPGL X); it cut about 2 to 2.5 % too long
    max_height_mm: float = 1200.0  # the knife axis (the drawing's height) is limited; the roll is not
    flip_knife: bool = False       # mirror the direction along the knife (the drawing's height)
    flip_roll: bool = False        # mirror the direction along the roll (the drawing's width)
    overlap_mm: float = 1.0
    blade_offset_mm: float = 0.0   # corner compensation not implemented yet (see FSD 8.2)
    flatten_tol_mm: float = 0.05
    exit_mm: float = 10.0          # after a cut the head parks this far beyond the last cut along the roll


def _local(tag):
    return tag.rsplit('}', 1)[-1]


TEXT_TAGS = {'text', 'tspan', 'textPath'}


def _is_hidden(el):
    """True if the element itself is not rendered (display:none / visibility:hidden)."""
    style = dict(
        (k.strip().lower(), v.strip().lower())
        for k, _, v in (d.partition(':') for d in (el.get('style') or '').split(';'))
        if k.strip())
    display = style.get('display', (el.get('display') or '').strip().lower())
    visibility = style.get('visibility', (el.get('visibility') or '').strip().lower())
    return display == 'none' or visibility in ('hidden', 'collapse')


def _norm(s):
    return ' '.join(s.split()).casefold()


def _converted_labels(root):
    """Text that Inkscape turned into paths: it keeps the string as `aria-label` on the path or group."""
    return [_norm(el.get('aria-label')) for el in root.iter()
            if _local(el.tag) not in TEXT_TAGS and el.get('aria-label')]


def _check_content(root, hidden=False, labels=None):
    """Reject unsupported content. Text that is invisible (itself or via an ancestor
    with display:none / visibility:hidden) is ignored, and so is a text that is already in the file
    as a path (the original Inkscape leaves behind); other content is always rejected."""
    labels = _converted_labels(root) if labels is None else labels
    for el in root:
        t = _local(el.tag)
        left_over = t == 'text' and any(_norm(''.join(el.itertext())) in lab for lab in labels
                                        if _norm(''.join(el.itertext())))
        el_hidden = hidden or _is_hidden(el) or left_over
        # A text element with no characters (e.g. an empty Inkscape text box) draws nothing.
        invisible_text = t in TEXT_TAGS and (el_hidden or not ''.join(el.itertext()).strip())
        if t in REJECT_TAGS and not invisible_text:
            raise ConversionError(REJECT_MSG[t])
        _check_content(el, el_hidden, labels)


def _length_to_mm(v):
    """Parse width/height attr to mm, None if absent or relative."""
    if not v:
        return None
    v = v.strip()
    for suf, f in (('mm', 1.0), ('cm', 10.0), ('in', 25.4), ('pt', 25.4 / 72),
                   ('pc', 25.4 / 6), ('px', 25.4 / 96)):
        if v.endswith(suf):
            return float(v[:-len(suf)]) * f
    if v.endswith('%'):
        return None
    return float(v) * 25.4 / 96


def _flatten(path, tol_px):
    """Return list of (points, closed) subpaths in user units (px)."""
    subs, cur, closed = [], [], False
    for seg in path:
        if isinstance(seg, Move):
            if len(cur) > 1:
                subs.append((cur, closed))
            cur, closed = [(seg.end.x, seg.end.y)], False
            continue
        if isinstance(seg, Close):
            closed = True
            if cur and (seg.end.x, seg.end.y) != cur[-1]:
                cur.append((seg.end.x, seg.end.y))
            continue
        n = max(1, min(200, int(math.ceil(seg.length(error=1e-3) / max(tol_px * 8, 1e-6)))))
        if seg.__class__.__name__ == 'Line':
            n = 1
        for i in range(1, n + 1):
            p = seg.point(i / n)
            cur.append((p.x, p.y))
    if len(cur) > 1:
        subs.append((cur, closed or (cur[0] == cur[-1])))
    return subs


def _area(pts):
    return 0.5 * sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))


def _inside(pt, poly):
    x, y, c = pt[0], pt[1], False
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0) + x0:
            c = not c
    return c


def _order_inner_first(subs):
    """F7: a shape nested inside more other closed shapes is cut earlier."""
    def depth(i):
        pts, closed = subs[i]
        return sum(1 for j, (q, qc) in enumerate(subs)
                   if j != i and qc and _inside(pts[0], q))
    return sorted(range(len(subs)), key=lambda i: -depth(i))


def _overlap(pts, dist):
    """Extend a closed outline past its start by `dist` (mm units already applied)."""
    out, left, prev = list(pts) + [pts[0]], dist, pts[0]
    for p in pts[1:] + [pts[0]]:
        d = math.dist(prev, p)
        if d >= left:
            t = left / d
            out.append((prev[0] + (p[0] - prev[0]) * t, prev[1] + (p[1] - prev[1]) * t))
            return out
        out.append(p)
        left -= d
        prev = p
    return out


def _to_hpgl(moves, s, end=(0.0, 0.0)):
    """HPGL program from (pen, [(x_mm, y_mm), ...]) moves, pen 'PU' or 'PD'. X is the roll, Y the
    knife. The head ends at `end` (x, y), by default the start point.

    No trailing SP0: on the HSP-1360 it seems to leave the plotter ignoring axis moves for the next
    job (only the knife moves) until it is power-cycled. The manual test square, which ended with
    PU0,0 only, could be repeated without a restart."""
    u = s.units_per_mm
    cmds = ['IN', 'SP1']
    cmds += [pen + ','.join(f'{round(x*u)},{round(y*u)}' for x, y in pts) for pen, pts in moves]
    cmds.append(f'PU{round(end[0]*u)},{round(end[1]*u)}')
    return ';'.join(cmds) + ';'


def test_square(size_mm, row_offset_mm, s: Settings = Settings()):
    """A closed square to check the knife settings, `row_offset_mm` along the knife (HPGL Y) from the
    start point, so that repeated tests lie side by side in a row. It starts at the origin: a negative
    position made the Helocut move wildly. Along X (the roll) it lies at 0 to `size_mm`."""
    x0, x1 = 0.0, size_mm * s.roll_scale
    y0, y1 = row_offset_mm * s.knife_scale, (row_offset_mm + size_mm) * s.knife_scale
    if y1 > s.max_height_mm:                               # Y is the knife axis
        raise ConversionError('No room for another test square; set a new starting point')
    pts = _overlap([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], s.overlap_mm)
    return _to_hpgl([('PU', pts[:1]), ('PD', pts[1:])], s)


def frame(width_mm, height_mm, s: Settings = Settings(), roll_offset_mm=0.0):
    """Outline of a drawing of this size (as returned by convert) with the blade UP: no PD at all.
    `roll_offset_mm` places it where a job would be cut after test squares (along the roll, HPGL X)."""
    r0 = roll_offset_mm * s.roll_scale
    corners = [(r0, 0.0), (r0 + width_mm, 0.0), (r0 + width_mm, height_mm), (r0, height_mm), (r0, 0.0)]
    return _to_hpgl([('PU', [c]) for c in corners], s)


def convert(svg_path, s: Settings = Settings(), roll_offset_mm=0.0):
    """Return (hpgl_string, (width_mm, height_mm)). Raises ConversionError.
    `roll_offset_mm` starts the drawing that much further along the roll, HPGL X (after test squares).
    The program ends with the head `s.exit_mm` beyond the last cut along the roll (X), so that the roll
    has moved the cut out and it can be taken off with the roll still installed."""
    try:
        root = ET.parse(svg_path).getroot()
    except ET.ParseError:
        raise ConversionError('File is not a valid SVG')
    if _local(root.tag) != 'svg':
        raise ConversionError('File is not an SVG')
    _check_content(root)

    w_mm = _length_to_mm(root.get('width'))
    h_mm = _length_to_mm(root.get('height'))
    vb = root.get('viewBox')
    if vb:
        vx, vy, vw, vh = [float(v) for v in vb.replace(',', ' ').split()]
        sx = (w_mm / vw) if w_mm else 25.4 / 96   # mm per user unit
        sy = (h_mm / vh) if h_mm else sx
        if w_mm and not h_mm:
            sy = sx
    else:
        sx = sy = 25.4 / 96
    # svgelements applies viewBox -> width/height itself (px); we only need mm scale.
    svg = SVG.parse(svg_path, reify=True)
    mm_per_px = 25.4 / 96

    subs = []
    for el in svg.elements():
        if not isinstance(el, Shape):
            continue
        if getattr(el, 'values', {}).get('visibility') == 'hidden' or \
           getattr(el, 'values', {}).get('display') == 'none':
            continue
        p = Path(el)
        p.reify()
        for pts, closed in _flatten(p, s.flatten_tol_mm / mm_per_px):
            subs.append(([(x * mm_per_px, y * mm_per_px) for x, y in pts], closed))
    if not subs:
        raise ConversionError('No cuttable shapes found in file')

    xs = [x for pts, _ in subs for x, _ in pts]
    ys = [y for pts, _ in subs for _, y in pts]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    width, height = (maxx - minx) * s.roll_scale, (maxy - miny) * s.knife_scale
    if height > s.max_height_mm:
        raise ConversionError(f'Drawing is {height:.0f} mm high; maximum is {s.max_height_mm:.0f} mm')

    def tf(p):  # F6: drawing starts at the set start point, no margin. Returns HPGL (X roll, Y knife)
        roll = (p[0] - minx) if not s.flip_roll else (maxx - p[0])
        knife = (p[1] - miny) if not s.flip_knife else (maxy - p[1])
        return ((roll + roll_offset_mm) * s.roll_scale, knife * s.knife_scale)

    moves = []
    for i in _order_inner_first(subs):
        pts, closed = subs[i]
        pts = [tf(p) for p in pts]
        if closed:
            if pts[0] == pts[-1]:
                pts = pts[:-1]
            pts = _overlap(pts, s.overlap_mm)
        moves += [('PU', pts[:1]), ('PD', pts[1:])]
    far = max(x for _, pts in moves for x, _ in pts)           # furthest point along the roll (X), shift included
    return _to_hpgl(moves, s, end=(far + s.exit_mm, 0.0)), (width, height)
