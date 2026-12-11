#!/usr/bin/env python3
"""Check, normalise and plot one SVG on an AxiDraw V3.

Runs on the Pi inside the venv that has pyaxidraw and svgelements.

    plot_svg.py FILE.svg [--preview] [--keep-normalised OUT.svg]
    plot_svg.py FILE.svg --frame        # trace the outline of the drawing's field with the pen UP

Exit codes: 0 plotted, 2 rejected (reason on stdout), 3 plotter error.

Why the SVG is rewritten first: pyaxidraw clips to the SVG page, and edges that
lie exactly on the far page border (right, bottom) are silently dropped. We
therefore flatten every shape to a path in millimetres, move the drawing's
top-left corner to the page origin (= the home corner, so the drawing starts
where the pen is parked) and make the page a few mm larger than the drawing.
"""
import argparse
import os
import sys
import tempfile
import xml.etree.ElementTree as ET

from svgelements import SVG, Matrix, Shape, Path, Text, Image, Angle, Point

# Plotter area as measured on the fablab machine, in the drawing's own orientation
# (as seen on screen, before ROTATE_CW_DEG): along the line of writing (drawing
# width) 300 mm, across it (drawing height) 200 mm.
MAX_WIDTH_MM = 300.0
MAX_HEIGHT_MM = 200.0
PAGE_MARGIN_MM = 5.0
# The machine is set up so that a plot comes out turned 90 deg counter-clockwise on
# the paper; pre-rotate every drawing clockwise by this angle to compensate.
ROTATE_CW_DEG = 90
FRAME_INSET_MM = 0.1                       # the frame outline lies this far inside the field
PX_PER_MM = 96.0 / 25.4          # svgelements resolves everything to 96 px/inch


class Rejected(Exception):
    pass


def invisible_text(el):
    """True for text that can never show on paper: no characters, or a white / unfilled
    original such as the one Inkscape's Hershey Text extension leaves next to its
    stroke paths (the plotter only draws strokes)."""
    if not (el.text or '').strip():
        return True
    fill, stroke = el.fill, el.stroke
    stroked = stroke is not None and stroke.value is not None and (stroke.alpha or 0) > 0
    if stroked:
        return False
    if fill is None or fill.value is None or not (fill.alpha or 0):
        return True                       # fill:none
    return (fill.red, fill.green, fill.blue) == (255, 255, 255)


def pen_frame_mm(svg_path):
    """(width, height) in mm of the frame whose top-left corner is the pen position, or None.

    Normally the drawing's own top-left corner goes to the pen. A file can instead fix the frame
    with the root attribute data-pen-frame="148x105": the SVG's origin (0,0) is then the pen
    position, and the drawing keeps its place inside the frame (used for text fields)."""
    try:
        value = ET.parse(svg_path).getroot().get('data-pen-frame')
    except ET.ParseError:
        return None
    if not value:
        return None
    try:
        w, h = (float(v) for v in value.lower().split('x'))
    except ValueError:
        raise Rejected('The file has an invalid data-pen-frame attribute (use e.g. "148x105").')
    if w <= 0 or h <= 0:
        raise Rejected('The file has an invalid data-pen-frame attribute (use e.g. "148x105").')
    return w, h


def normalise(svg_path, rotate_cw_deg=ROTATE_CW_DEG):
    """Return (svg_text, width_mm, height_mm) ready for pyaxidraw."""
    doc = SVG.parse(svg_path, reify=True)
    shapes = []
    for el in doc.elements():
        if isinstance(el, Text) and invisible_text(el):
            continue
        if isinstance(el, (Text, Image)):
            kind = 'text' if isinstance(el, Text) else 'an image'
            raise Rejected(f'The file contains {kind}. Convert text to paths '
                           '(Inkscape: Path > Object to Path) and remove images.')
        if isinstance(el, Shape):
            if getattr(el, 'values', {}).get('visibility') == 'hidden':
                continue
            if getattr(el, 'values', {}).get('display') == 'none':
                continue
            shapes.append(el)
    rot = Matrix.rotate(Angle.degrees(rotate_cw_deg))   # clockwise on screen (y points down)
    paths = [abs(Path(s) * rot) for s in shapes]
    paths = [p for p in paths if len(p) > 0]
    if not paths:
        raise Rejected('The file contains nothing that can be drawn.')

    boxes = [p.bbox() for p in paths]
    boxes = [b for b in boxes if b is not None]
    frame = pen_frame_mm(svg_path)
    if frame:
        # fixed frame: its top-left corner is the pen position, the drawing keeps its place in it
        fw, fh = frame[0] * PX_PER_MM, frame[1] * PX_PER_MM
        corners = [Point(cx, cy) * rot for cx, cy in ((0, 0), (fw, 0), (0, fh), (fw, fh))]
        x0, y0 = min(c.x for c in corners), min(c.y for c in corners)
        x1, y1 = max(c.x for c in corners), max(c.y for c in corners)
        tol = 0.5 * PX_PER_MM
        if (min(b[0] for b in boxes) < x0 - tol or min(b[1] for b in boxes) < y0 - tol
                or max(b[2] for b in boxes) > x1 + tol or max(b[3] for b in boxes) > y1 + tol):
            raise Rejected(f'The drawing does not fit into its {frame[0]:.0f} x {frame[1]:.0f} mm field.')
    else:
        x0 = min(b[0] for b in boxes)
        y0 = min(b[1] for b in boxes)
        x1 = max(b[2] for b in boxes)
        y1 = max(b[3] for b in boxes)
    w_mm = (x1 - x0) / PX_PER_MM
    h_mm = (y1 - y0) / PX_PER_MM
    # Check in the drawing's own orientation: a 90/270 deg rotation swaps width and height.
    turned = round(rotate_cw_deg / 90) % 2 == 1
    dw, dh = (h_mm, w_mm) if turned else (w_mm, h_mm)
    if dw > MAX_WIDTH_MM + 0.01 or dh > MAX_HEIGHT_MM + 0.01:
        raise Rejected(f'The drawing is {dw:.0f} x {dh:.0f} mm; the plotter area is '
                       f'{MAX_WIDTH_MM:.0f} mm wide x {MAX_HEIGHT_MM:.0f} mm high.')

    # px -> mm and shift the top-left of the drawing to the page origin.
    m = Matrix.translate(-x0, -y0) * Matrix.scale(1 / PX_PER_MM)
    ds = []
    for p in paths:
        q = abs(Path(p) * m)
        ds.append(q.d())
    page_w = w_mm + PAGE_MARGIN_MM
    page_h = h_mm + PAGE_MARGIN_MM
    body = '\n'.join(
        f'<path d="{d}" fill="none" stroke="black" stroke-width="0.2"/>' for d in ds)
    text = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{page_w:.3f}mm" '
            f'height="{page_h:.3f}mm" viewBox="0 0 {page_w:.3f} {page_h:.3f}">\n'
            f'{body}\n</svg>\n')
    return text, w_mm, h_mm


def check(svg_path):
    """Validate a file without touching the plotter. Returns the drawing size (width, height)
    in mm as seen on screen; raises Rejected with a message meant for the user."""
    try:
        _, w_mm, h_mm = normalise(svg_path)
    except Rejected:
        raise
    except Exception as e:                       # unparsable file
        raise Rejected(f'The file could not be read as SVG ({e}).')
    return (h_mm, w_mm) if round(ROTATE_CW_DEG / 90) % 2 == 1 else (w_mm, h_mm)


def frame_svg(svg_path):
    """An SVG with only the outline of the field the pen would use for this file, in the file's own
    orientation. Run through normalise() it gets exactly the rotation, margin and start point of a real plot.
    Field: the file's data-pen-frame, else the size of the drawing (its bounding box)."""
    frame = pen_frame_mm(svg_path)
    w, h = frame if frame else _screen_size(svg_path)
    i = FRAME_INSET_MM                           # not exactly on the border: pyaxidraw drops edges that lie on it
    path = f'M {i} {i} L {w - i:.3f} {i} L {w - i:.3f} {h - i:.3f} L {i} {h - i:.3f} Z'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.3f}mm" height="{h:.3f}mm" '
            f'viewBox="0 0 {w:.3f} {h:.3f}" data-pen-frame="{w:.3f}x{h:.3f}">\n'
            f'<path d="{path}" fill="none" stroke="black" stroke-width="0.2"/>\n</svg>\n')


def _screen_size(svg_path):
    _, w_mm, h_mm = normalise(svg_path, 0)       # unrotated: the drawing as seen on screen
    return w_mm, h_mm


def pen_never_down(options):
    """Make a plot move with the pen up: 'down' is the same height as 'up', and the slow pen-down
    speed is not used. The servo is never sent to a lower position."""
    options.pen_pos_down = options.pen_pos_up
    options.speed_pendown = options.speed_penup
    options.pen_delay_down = 0


def release_motors():
    """Pen up and motors off, so the plotter can be moved to a new starting position.
    Runs even after an error or a stop. A failure here must not hide the plot result."""
    try:
        from pyaxidraw import axidraw
        ad = axidraw.AxiDraw()
        ad.plot_setup()
        ad.options.mode = 'manual'
        ad.options.manual_cmd = 'disable_xy'      # also raises the pen first
        ad.plot_run()
        print('Motors released')
    except Exception as e:
        print(f'Could not release the motors: {e}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('svg')
    ap.add_argument('--preview', action='store_true', help='simulate only, do not move')
    ap.add_argument('--keep-normalised', metavar='OUT')
    ap.add_argument('--frame', action='store_true', help='trace the outline of the field with the pen up; nothing is drawn')
    ap.add_argument('--rotate', type=float, default=ROTATE_CW_DEG,
                    help='clockwise rotation in degrees applied before plotting')
    args = ap.parse_args()

    try:
        if args.frame:
            # never next to the input file: in a job folder it would be taken for another job
            fd, tmp = tempfile.mkstemp(prefix='frame-', suffix='.svg')      # mkstemp: mode 0600
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(frame_svg(args.svg))
            try:
                text, w_mm, h_mm = normalise(tmp, args.rotate)
            finally:
                os.remove(tmp)
        else:
            text, w_mm, h_mm = normalise(args.svg, args.rotate)
    except Rejected as e:
        print(f'REJECTED: {e}')
        return 2
    except Exception as e:                       # unparsable file
        print(f'REJECTED: The file could not be read as SVG ({e}).')
        return 2

    out = args.keep_normalised or args.svg + '.normalised.svg'
    with open(out, 'w', encoding='utf-8') as f:
        f.write(text)
    print(f'{"Frame" if args.frame else "Drawing"} {w_mm:.1f} x {h_mm:.1f} mm')

    from pyaxidraw import axidraw
    ad = axidraw.AxiDraw()
    ad.plot_setup(out)
    ad.options.model = 1                          # AxiDraw V3
    ad.options.report_time = True
    ad.options.preview = args.preview
    if args.frame:
        pen_never_down(ad.options)
    try:
        ad.plot_run()
        code = ad.errors.code
    finally:
        if not args.preview:
            release_motors()                      # so the carriage can be moved by hand
    print(f'Plotter error code: {code}')
    return 0 if code == 0 else 3


if __name__ == '__main__':
    sys.exit(main())
