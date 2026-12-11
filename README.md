# Plotter and Label Server

Two plotters added to the fablab's existing
[EasyLabelPrinting](https://github.com/JonahPi/EasyLabelPrinting_Make) system: a vinyl cutter
(Helocut HSP-1360) and a pen plotter (AxiDraw V3). Both are free to use. See
[FSD_PlotterLabelServer.md](FSD_PlotterLabelServer.md) for the full design.

Users copy an SVG into the drop folder of their plotter on the NAS:

```
\\fablabnas\scratch\0_Printserver-Plotter\Drop here Helocut    (vinyl cutter)
\\fablabnas\scratch\0_Printserver-Plotter\Drop here Axidraw    (pen plotter)
```

The Pi checks the file and shows a QR code on the e-paper display. Nothing is cut or drawn until someone
scans the code with a phone and taps **Start**. Both plotters share one display, one QR code and one
release: the oldest waiting job is shown first, and only one job runs at a time.

`Waiting`, `Cutting`, `Done` and `Failed` are shared. A device's files are named
`<job>_<Device>_<name>`, for example `0007_Helocut_logo.svg` or `0008_Axidraw_logo.svg`.

Before **Start**, **Rahmen** moves the head along the outline of the job with the pen or blade up, and for the
vinyl cutter **Testquadrat 15 mm** cuts a small square to check the knife settings. The label forms of the app
(all except QR-Code) can also send a label to the pen plotter, in handwriting or ISO 3098 lettering.

## What is in this repository

This repository holds only what is new or changed. EasyLabelPrinting itself is not modified here.

| Path | What it is |
| --- | --- |
| `pi/plotter/` | The plotter module: SVG to HPGL (`svg_to_hpgl.py`), serial output (`serial_out.py`), AxiDraw runner (`axidraw_out.py`), NAS folder queue per device (`jobqueue.py`), the two queues behind one release (`group.py`), release logic and display state (`controller.py`), e-paper screens (`screens.py`), and unit tests |
| `pi/main.py`, `pi/config.py`, `pi/mqtt_client.py` | EasyLabelPrinting's Pi files with the plotters wired in. They are based on `EasyLabelPrinting_Make` at commit `18551b8` |
| `axidraw/plot_svg.py` | Checks, rewrites and plots one SVG on the AxiDraw, then releases the motors. Runs on the Pi in its own virtual environment |
| `axidraw/watch_dropfolder.py`, `DropHere/` | The test setup from before the integration: a watcher on a PC that sends files to the Pi, without QR release. Not used by the service |
| `docs/app.js`, `docs/style.css`, `docs/sw.js` | The web app with the label forms and the plotter page. The app is served from the `EasyLabelPrinting` repository's GitHub Pages, where these files are also published |
| `wiki/` | Wiki texts (German, MediaWiki markup): `Pen_plotter.wiki.txt`, `Schneideplotter_Helo_HSP-1360.wiki.txt` and `EasyLabel_App.wiki.txt`. App screenshots for the wiki are in `wiki/images/` (upload them with the same file names) |
| `pi/requirements-plotter.txt` | Extra Python packages for the service (`python3-svgelements`, `python3-serial` from apt on the Pi) |

## Install on the Pi

1. Install the packages: `sudo apt install python3-svgelements python3-serial`.
2. Mount the NAS folder at `/mnt/plotter`. Add this line to `/etc/fstab`, with the credentials in
   `/etc/plotter-nas.cred` (mode 600, `username=` and `password=`):

   ```
   //fablabnas/scratch/0_Printserver-Plotter /mnt/plotter cifs credentials=/etc/plotter-nas.cred,uid=pi,gid=pi,file_mode=0664,dir_mode=0775,iocharset=utf8,_netdev,nofail,x-systemd.automount,x-systemd.mount-timeout=15 0 0
   ```

3. **AxiDraw:** create a virtual environment and install the AxiDraw library, the XML library it needs, and the script:

   ```
   python3 -m venv ~/axidraw-venv
   ~/axidraw-venv/bin/pip install svgelements hershey-fonts https://cdn.evilmadscientist.com/dl/ad/public/AxiDraw_API.zip
   sudo apt install libxslt1.1
   mkdir -p ~/axidraw && cp -r axidraw/plot_svg.py axidraw/handwriting.py axidraw/fonts ~/axidraw/
   ```

   The user `pi` must be in the group `dialout` (it is by default). Check the connection with
   `~/axidraw-venv/bin/python -I ~/axidraw/plot_svg.py some.svg --preview`, which simulates the plot.
4. Copy `pi/plotter/` and the three Pi files over `~/EasyLabelPrinting/pi/`, then `sudo systemctl restart easylabel`.
   The service creates the drop folders and the shared folders on the NAS.
5. Settings are in `pi/config.py`: the `PLOTTER_*` entries for the vinyl cutter (port, baud rate, scale,
   maximum height, direction) and the `AXIDRAW_*` entries for the pen plotter (drop folder, script folder, Python).
   Set `AXIDRAW_ENABLED = False` to run the vinyl cutter alone.

If a plotter does not start, check the Pi's power supply first. Undervoltage makes the USB devices drop out
(`vcgencmd get_throttled` shows `0x50000` after it happened).

## Tests

From the `pi` folder:

```
python -m unittest plotter.test_svg_to_hpgl plotter.test_jobqueue plotter.test_screens plotter.test_controller plotter.test_group plotter.test_axidraw_out plotter.test_textjobs plotter.test_headmoves
```

## Status

Both plotters work end to end on the fablab Pi: file on the NAS, QR code on the display, release from a phone,
cut or plot. Open items (calibration along the knife, the direction test cut for the vinyl cutter, power supply,
blade offset and the acceptance tests) are listed in the FSD, section 7.3.
