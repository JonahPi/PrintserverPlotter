#!/usr/bin/env python3
"""Watch DropHere and plot each new SVG on the AxiDraw Pi (test setup, no QR release).

    python watch_dropfolder.py [--preview] [--host pi@192.168.11.200]

A file is picked up once its size has been stable for two polls. It is copied to
the Pi, plotted by ~/axidraw/plot_svg.py, then moved to DropHere/Done or
DropHere/Failed (with a .reason.txt). Files are plotted one at a time, oldest first.
"""
import argparse
import os
import shutil
import subprocess
import time
from pathlib import Path

DROP = Path(__file__).resolve().parent.parent / 'DropHere'
REMOTE_DIR = 'axidraw-jobs'
REMOTE_PY = '~/axidraw-venv/bin/python -I ~/axidraw/plot_svg.py'
SSH_OPTS = ['-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8']


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def settle(path, last):
    """True when the file size hasn't changed since the previous poll."""
    try:
        size = path.stat().st_size
    except OSError:
        return False
    ok = size > 0 and last.get(path) == size
    last[path] = size
    return ok


def plot(path, host, preview):
    name = path.name
    remote = f'{REMOTE_DIR}/{int(time.time())}_{name.replace(" ", "_")}'
    r = run(['ssh', *SSH_OPTS, host, f'mkdir -p {REMOTE_DIR}'])
    if r.returncode:
        return 'error', f'Cannot reach the plotter Pi: {r.stderr.strip()}'
    r = run(['scp', '-q', *SSH_OPTS, str(path), f'{host}:{remote}'])
    if r.returncode:
        return 'error', f'Copy to the Pi failed: {r.stderr.strip()}'
    cmd = f'{REMOTE_PY} {remote}' + (' --preview' if preview else '')
    r = run(['ssh', *SSH_OPTS, host, cmd])
    out = (r.stdout + r.stderr).strip()
    run(['ssh', *SSH_OPTS, host, f'rm -f {remote} {remote}.normalised.svg'])
    if r.returncode == 0:
        return 'done', out
    return ('rejected' if r.returncode == 2 else 'error'), out


def finish(path, state, text):
    folder = DROP / ('Done' if state == 'done' else 'Failed')
    folder.mkdir(exist_ok=True)
    dest = folder / f'{time.strftime("%Y%m%d-%H%M%S")}_{path.name}'
    shutil.move(str(path), str(dest))
    if state != 'done':
        Path(str(dest) + '.reason.txt').write_text(text + '\n', encoding='utf-8')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default='pi@192.168.11.200')
    ap.add_argument('--preview', action='store_true', help='simulate, do not move the pen')
    args = ap.parse_args()
    DROP.mkdir(exist_ok=True)
    print(f'Watching {DROP}' + ('  [PREVIEW ONLY]' if args.preview else ''))
    last = {}
    while True:
        files = sorted((p for p in DROP.glob('*') if p.is_file() and p.suffix.lower() == '.svg'),
                       key=lambda p: p.stat().st_mtime)
        for p in files:
            if not settle(p, last):
                continue
            print(f'{time.strftime("%H:%M:%S")}  plotting {p.name} ...', flush=True)
            state, text = plot(p, args.host, args.preview)
            last.pop(p, None)
            print(f'{time.strftime("%H:%M:%S")}  {state}: {text.splitlines()[-1] if text else ""}')
            finish(p, state, text)
            break                       # re-scan so the oldest file always goes first
        time.sleep(1.5)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
