"""Find out whether a job can start where the head stands, without setting the origin at the plotter.

Stop the service first, so only one program talks to the plotter:  sudo systemctl stop easylabel
The blade stays up. Run from the folder that holds `plotter/`:
    python3 -m plotter.probe --pr 1    # relative moves: the roll goes 30 mm (works) or 15 mm
    python3 -m plotter.probe --pr 2    # other spelling: 30 mm (works) or no movement
    python3 -m plotter.probe --where   # ask the plotter for its position; moves nothing
"""
import argparse

# 15 mm twice along the roll (600 units = 15 mm).
PR_TESTS = {1: 'IN;SP1;PR;PU600,0;PU600,0;', 2: 'IN;SP1;PU;PR600,0;PR600,0;'}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument('--pr', type=int, choices=sorted(PR_TESTS), help='test relative moves')
    what.add_argument('--where', action='store_true', help='query the position')
    ap.add_argument('--port', default='/dev/ttyUSB0')
    ap.add_argument('--baud', type=int, default=9600)
    a = ap.parse_args()
    import serial  # imported late so --help runs without pyserial
    with serial.Serial(a.port, a.baud, xonxoff=True, timeout=3) as ser:
        if a.pr:
            print(PR_TESTS[a.pr])
            ser.write(PR_TESTS[a.pr].encode())
            ser.flush()
            return
        for cmd in ('OI;', 'OA;', 'OH;'):      # model, actual position, hard-clip limits
            ser.reset_input_buffer()
            ser.write(cmd.encode())
            print(cmd, repr(ser.read_until(b'\r', 100)))


if __name__ == '__main__':
    main()
