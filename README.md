# Plotter and Label Server

A vinyl plotter (Helocut HSP-1360) added to the fablab's existing
[EasyLabelPrinting](https://github.com/JonahPi/EasyLabelPrinting_Make) system. See
[FSD_PlotterLabelServer.md](FSD_PlotterLabelServer.md) for the full design.

Users copy an SVG into `\fablabnas\scratch\0_Printserver-Plotter\Drop here`. The Pi checks it, shows a
QR code on the e-paper display, and cuts only after someone scans the code with a phone and taps **Start**.

## What is in this repository

This repository holds only what is new or changed. EasyLabelPrinting itself is not modified here.

| Path | What it is |
| --- | --- |
| `pi/plotter/` | New module: SVG to HPGL (`svg_to_hpgl.py`), serial output (`serial_out.py`), NAS folder queue (`jobqueue.py`), release logic and display state (`controller.py`), e-paper screens (`screens.py`), and unit tests |
| `pi/main.py`, `pi/config.py`, `pi/mqtt_client.py` | EasyLabelPrinting's Pi files with the plotter wired in. They are based on `EasyLabelPrinting_Make` at commit `18551b8` |
| `docs/app.js`, `docs/sw.js` | The web app with the plotter page (Start and Cancel). The app is served from the `EasyLabelPrinting` repository's GitHub Pages, where these two files were also published |
| `pi/requirements-plotter.txt` | Extra Python packages (`python3-svgelements`, `python3-serial` from apt on the Pi) |

## Install on the Pi

1. Install the packages: `sudo apt install python3-svgelements python3-serial`.
2. Mount the NAS folder at `/mnt/plotter`. Add this line to `/etc/fstab`, with the credentials in
   `/etc/plotter-nas.cred` (mode 600, `username=` and `password=`):

   ```
   //fablabnas/scratch/0_Printserver-Plotter /mnt/plotter cifs credentials=/etc/plotter-nas.cred,uid=pi,gid=pi,file_mode=0664,dir_mode=0775,iocharset=utf8,_netdev,nofail,x-systemd.automount,x-systemd.mount-timeout=15 0 0
   ```

3. Copy `pi/plotter/` and the three Pi files over `~/EasyLabelPrinting/pi/`, then `sudo systemctl restart easylabel`.
4. Settings (port, baud rate, scale, maximum width) are the `PLOTTER_*` entries in `pi/config.py`.

## Tests

From the `pi` folder: `python -m unittest plotter.test_svg_to_hpgl plotter.test_jobqueue plotter.test_screens plotter.test_controller`

## Status

Working end to end. Open items (calibration of the X axis, power supply, maximum width, blade offset
and the acceptance tests) are listed in the FSD, section 7.3.
