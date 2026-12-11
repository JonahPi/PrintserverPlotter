# MQTT
MQTT_BROKER = "broker.hivemq.com"
MQTT_PORT_TLS = 8883
MQTT_KEEPALIVE = 60

# PWA
PWA_BASE_URL = "https://jonahpi.github.io/EasyLabelPrinting/"

# Timing
QR_REFRESH_INTERVAL_SECONDS = 300   # 5 minutes
PRINTER_CHECK_INTERVAL_SECONDS = 60 # 1 minute

# Printer — QL-820NWB via USB
PRINTER_IDENTIFIER = "usb://0x04f9:0x209d"  # verify PID with lsusb; fallback: "file:///dev/usb/lp0"
PRINTER_MODEL = "QL-820NWB"
PRINTER_BACKEND = "pyusb"
LABEL_MEDIA = "50"  # 50mm endless

# Network watchdog
NET_WATCHDOG_INTERVAL_SECONDS = 30   # ping interval
NET_WATCHDOG_FAIL_THRESHOLD   = 3    # consecutive failures before interface reset
NET_WATCHDOG_PING_HOST        = "8.8.8.8"
NET_WATCHDOG_IFACE            = "wlan0"

# E-Paper (Waveshare 1.54" 200x200, SPI)
EPAPER_WIDTH = 200
EPAPER_HEIGHT = 200

# QR image
QR_IMAGE_SIZE = 200   # pixels — fills the 200x200 display
QR_BORDER_BOXES = 1   # minimal quiet zone

# Plotter — Helocut HSP-1360 via USB-serial, jobs from the NAS folder
PLOTTER_ENABLED        = True
PLOTTER_PORT           = "/dev/ttyUSB0"
PLOTTER_BAUD           = 9600           # 8N1, XON/XOFF
PLOTTER_JOB_ROOT       = "/mnt/plotter" # NAS share mounted via /etc/fstab; Waiting/Cutting/Done/Failed are shared
PLOTTER_DROP_FOLDER    = "Drop here Helocut"
PLOTTER_UNITS_PER_MM   = 40
# Axes (measured 2026-12-11): HPGL X = roll (any length), HPGL Y = knife (limit 1200 mm).
# The drawing's width runs along the roll, its height along the knife.
PLOTTER_KNIFE_SCALE    = 1.0            # along the knife (HPGL Y)
PLOTTER_ROLL_SCALE     = 1.0            # along the roll (HPGL X); calibrate: it cut about 2 to 2.5 % too long
PLOTTER_MAX_HEIGHT_MM  = 1200           # the drawing's height, along the knife
PLOTTER_FLIP_KNIFE     = True           # set by a test cut with an asymmetric shape ("R")
PLOTTER_FLIP_ROLL      = False
PLOTTER_OVERLAP_MM     = 1.0
PLOTTER_BLADE_OFFSET_MM = 0.0           # corner compensation not implemented yet
PLOTTER_TEST_SQUARE_MM = 15.0           # knife test square, offered in the app before Start
PLOTTER_TEST_GAP_MM    = 5.0            # between test squares, and between them and the job
PLOTTER_EXIT_MM        = 10.0           # after a cut the head parks this far beyond the last cut along the roll
PLOTTER_SCAN_INTERVAL_SECONDS = 2
PLOTTER_FILE_STABLE_SECONDS   = 3
PLOTTER_KEEP_DAYS      = 7
PLOTTER_KEY_TTL_SECONDS = 300

# AxiDraw V3 pen plotter - a second queue behind the same QR release (one job at a time)
AXIDRAW_ENABLED        = True
AXIDRAW_DROP_FOLDER    = "Drop here Axidraw"                # in PLOTTER_JOB_ROOT; Waiting/Cutting/Done/Failed are shared
AXIDRAW_SCRIPT_DIR     = "/home/pi/axidraw"                 # holds plot_svg.py
AXIDRAW_PYTHON         = "/home/pi/axidraw-venv/bin/python" # venv with pyaxidraw, svgelements and hershey-fonts

# Handwriting text typed in the app (one job per copy; the text is never kept, logged or shown)
AXIDRAW_TEXT_ENABLED   = True
AXIDRAW_TEXT_FORMATS   = ("postkarte", "halbe", "adress")   # post card, half, address label (see handwriting.py)
AXIDRAW_TEXT_FONTS     = ("hand", "norm")  # handwriting, ISO 3098 Normschrift
AXIDRAW_TEXT_FONT_SIZES = (3, 4, 5, 6)     # capital height in mm; the app also offers "var"
AXIDRAW_TEXT_MAX_CHARS = 600
AXIDRAW_TEXT_MAX_COPIES = 20
AXIDRAW_TEXT_MAX_WAITING = 20      # waiting text jobs in total
AXIDRAW_TEXT_KEEP_HOURS = 6        # a text nobody started is dropped after this long
