# FSD: Plotter and Label Server (Helocut and AxiDraw)

**Date:** 2026-12-11
**Status:** Both plotters work end to end on the Pi: file on the NAS, QR code on the display, release from a phone, cut (Helocut) or plot (AxiDraw). Still open: the direction test cut and calibration of the Helocut, blade offset, the Pi's power supply, and the acceptance tests in section 8.

**Built, not yet deployed (2026-12-11):** plotting of every label except the QR code on the AxiDraw (section 9), font and font size choice, the frame preview ("Rahmen") and a 15 mm knife test square on the Helocut (section 10). The fablab Pi and the published app still run the older version. **Pick up at section 9.4.**

[TOC]

## 1. Summary

Fablab users cut vinyl or draw with a pen by copying an SVG file into the network folder of the plotter from a fablab computer or laptop. A Raspberry Pi checks the file and shows a QR code on its e-paper display. Scanning the code with a phone and tapping **Start** releases the job to the Helocut HSP-1360 (vinyl cutter) or the AxiDraw V3 (pen plotter). Both machines are free to use.

The plotters are further devices in the existing EasyLabelPrinting system. The label printer and both plotters share one Raspberry Pi 2 B, the display, the web app (PWA) and the MQTT broker.

### Decisions

| Topic | Decision | Reason |
| --- | --- | --- |
| Raspberry Pi | Label printer's Pi 2 B | It stands next to the plotter and has free USB ports |
| Inkcut | Not used | It needs someone to operate it on screen |
| Placing a job | Folder on the fablab NAS | Fablab computers already reach the NAS, and users install nothing. The Pi mounts the same folder |
| Releasing a job | QR code and phone | Proves that someone is standing at the plotter |
| Phone connection | Public MQTT broker | The phone can be on any network, including mobile data |
| AxiDraw software | `pyaxidraw` in its own virtual environment, started as a separate process | Keeps its libraries out of the label printer's Python, and a plot can be stopped by ending the process |
| Several plotters | One queue per device behind one release and one QR code | The display and the app stay as they are. The oldest waiting job over both devices is shown |
| One job at a time | A second release while either plotter is busy is answered with `busy` | One display and one QR code. A long vinyl cut blocks the AxiDraw until it is done |
| Text from the app | Rendered on the Pi in the AxiDraw environment, one job per copy | Hershey fonts are only in that environment, and every copy needs its own release so the user can change the paper (section 9) |
| Folders | One drop folder per device, shared `Waiting`, `Cutting`, `Done` and `Failed` | Users choose the plotter by where they drop the file. Files carry the device name (`0007_Helocut_…`, `0008_Axidraw_…`) |

## 2. User workflow

Nothing is cut or drawn until someone at the plotter scans the code on the display.

1. Open `\\fablabnas\scratch\0_Printserver-Plotter` on a fablab computer and copy the SVG into **Drop here Helocut** (vinyl cutter) or **Drop here Axidraw** (pen plotter).
2. Helocut: load the vinyl and set the starting point on the plotter. AxiDraw: load paper and a pen and move the pen by hand to the home corner (top left).
3. Check the job on the display, scan the QR code with a phone and tap **Start**.
4. Helocut: set the plotter to online if it isn't already. Cutting starts. AxiDraw: it plots at once. When it has finished, it lifts the pen and releases the motors, so it can be moved to a new starting position by hand.
5. To stop, delete the file from **Cutting**. The AxiDraw then lifts the pen and releases the motors. For the Helocut, also press **Pause** on the plotter. Which plotter button aborts a cut at once is still to be confirmed.

Plotting a file workflow:

```mermaid
flowchart LR
    drop["Drop here Helocut / Axidraw"] --> check{"Can it be cut or drawn?"}
    check -- yes --> waiting["Waiting<br/>until QR release"]
    check -- no --> failed["Failed<br/>with a reason file"]
    waiting -- Start --> cutting["Cutting<br/>Helocut: starts when online<br/>AxiDraw: starts at once"]
    waiting -- cancelled --> failed
    cutting --> done["Done"]
    cutting -- stopped --> failed
```

## 3. Display and QR release

The display shows the next job or the latest error. Waiting labels come first because they print in seconds.

| State | Display shows |
| --- | --- |
| Ready | "Ready" and the folder address with both drop folders |
| Job waiting | Job number, file name, size in mm, number of jobs behind it, QR code |
| Released, plotter offline | "Set plotter to online" |
| Cutting | File name and progress |
| Failed | File name and reason, such as "Convert text to paths" |
| AxiDraw job waiting | The same, with `[Axidraw]` in front of the file name (`[Helocut]` for the cutter) |
| AxiDraw plotting | "Drawing", file name and progress (estimated from the expected plotting time) |
| No network | "No connection" |

The QR code opens the EasyLabelPrinting PWA, extended by a plotter page with **Start** and **Cancel** buttons. The link carries `dev=axidraw` for AxiDraw jobs, so the page says "Penplotter Auftrag" and describes a pen plot. The same code and the same messages serve both plotters, because job numbers are shared over both devices.

Anyone can read and send messages on a public broker, so each release is protected:

- Each QR code contains a random key. It works once and expires after 5 minutes.
- The Pi ignores messages without the current key.
- Opening the link never starts the blade. The user has to tap **Start**.
- File names and drawings never go through the broker. The app shows only the job number.
- The app confirms the action only after the Pi has replied.

### Axes

**Measured on the machine (2026-12-11, blade-up probes):** HPGL **X is the roll movement** (any length), and X+ moves like the plotter's X+ key. HPGL **Y is the knife** (at most 1200 mm), and Y+ moves it to the left. So HPGL uses the same axes as the plotter's sticker (x = roll, y = knife). Earlier versions assumed the opposite, so the coordinate system came out turned by 90 degrees and the first test squares went the wrong way.

The drawing's **width runs along the roll (X)** and its **height along the knife (Y, limit 1200 mm)**. The test squares form a row along Y, the 20 mm shift of every cut and Rahmen and the park position (10 mm beyond the cut) are along X. The code and `pi/config.py` use the names *knife* (HPGL Y) and *roll* (HPGL X).

**Directions (open, to be checked):** after the axis correction the direction options are `PLOTTER_FLIP_KNIFE = True` and `PLOTTER_FLIP_ROLL = False`. This is a best estimate, not measured: the output of an asymmetric shape ("R", section 7.3) must be checked, and if it comes out mirrored or upside down, the two flags are changed accordingly.

The AxiDraw is set up so that a plot comes out turned 90 degrees counterclockwise on the paper. `plot_svg.py` therefore rotates every drawing 90 degrees clockwise before plotting (`ROTATE_CW_DEG`), and the result looks as it does on screen. The size limit applies to the drawing as it looks on screen.

## 4. Hardware

| Part | Use | Connection to the Pi |
| --- | --- | --- |
| Raspberry Pi 2 B | Runs the label printer and both plotters | |
| Helocut HSP-1360 | Cuts vinyl | Old USB-to-serial converter, free USB port (`/dev/ttyUSB0`) |
| AxiDraw V3 (EiBotBoard) | Draws with a pen | USB, appears as `/dev/ttyACM0` |
| Brother QL-820NWB | Prints labels | USB |
| 1.54" e-paper display (200 × 200 px) | Shared by both devices | SPI |
| Edimax Wi-Fi adapter | Network | USB |

If the old converter doesn't work with Linux, replace it with a current one.

The Pi powers the label printer, the converter, the AxiDraw and the Wi-Fi adapter over USB. After the AxiDraw was added, the converter dropped out once (`failed to send control message`) and had to be replugged. `vcgencmd get_throttled` reports `0x50000`: undervoltage has happened. The power supply (section 7.3) is therefore more urgent than before.

The plotter must be able to pause the data when it is offline or its memory is full. This can be a software handshake (XON/XOFF), or a hardware handshake if the converter supports it.

### E-paper wiring (existing)

| Display pin | Pi pin | GPIO |
| --- | --- | --- |
| VCC | 17 | 3.3 V |
| GND | 20 | GND |
| DIN | 19 | 10 |
| CLK | 23 | 11 |
| CS | 24 | 8 |
| DC | 22 | 25 |
| RST | 11 | 17 |
| BUSY | 18 | 24 |

## 5. Functional requirements

The first version cuts one file at a time, at its original size. Blade pressure and speed are set on the plotter, not by the Pi.

| ID | Area | Requirement |
| --- | --- | --- |
| F1 | Pickup | Check a file only after it has finished copying. |
| F2 | Size | Cut at the real size stored in the SVG. If it has only pixel sizes, assume 96 pixels per inch. |
| F3 | Content | Cut or draw the path of every visible shape. Ignore colour and line thickness. |
| F4 | Content | Reject files that contain text, images or clipping masks (the AxiDraw: text and images). The reason file tells the user to convert text to paths. Text that draws nothing is ignored: text with no characters, text that is not rendered (`display:none`, `visibility:hidden`), and for the AxiDraw white or unfilled text, such as the original that Inkscape's Hershey Text extension leaves behind. |
| F5 | Height | Helocut: reject drawings higher than the maximum cutting height of 1200 mm. The height runs along the knife. The width runs along the roll and has no limit. |
| F6 | Position | Start the drawing at the point set on the plotter, without empty margins. |
| F7 | Quality | Cut inner shapes before outer ones. Correct for the blade offset and overlap the ends of closed shapes. |
| F8 | Queue | Queue further files in order of arrival, over both plotters. Each one needs its own release. |
| F9 | Release | Cut only after someone scans the job's QR code and taps **Start**. |
| F10 | Security | Accept **Start** and **Cancel** only with the waiting job's current key. |
| F11 | Plotter offline | Hold a released file and start it as soon as the plotter is online. |
| F12 | Stop | Stop sending data when the file is deleted from **Cutting**, then lift the blade. |
| F13 | Restart | After a power cut, move any released file to **Failed**. Never resume a cut. |
| F14 | No connection | If the internet or the broker is down, keep jobs waiting and show it on the display. A running cut continues. |
| F15 | Display | Show the next job, progress and errors on the e-paper display. |
| F16 | Label printer | Label printing keeps working during a cut. |
| F17 | Clean-up | Delete files from **Done** and **Failed** after 7 days. |
| F18 | AxiDraw | Draw within an area of 300 mm × 200 mm (the drawing's width × height as on screen). Reject larger drawings. Start at the home corner without empty margin. |
| F19 | AxiDraw | After every plot, also after an error or a stop, lift the pen and release the motors, so the plotter can be moved to a new starting position by hand. |
| F20 | Devices | One drop folder and one queue per plotter, one release and one QR code for both. Job numbers are shared. Show the oldest waiting job. Run only one job at a time over both plotters: a release while one runs is answered with `busy`. Each queue handles only its own files, also after a restart. |
| F21 | Text | The Pi accepts text typed in the app on `easyplot/text` and draws it in handwriting on the AxiDraw, in one of the formats of section 9.1. |
| F22 | Text | The text always starts at the pen's position: the pen sits on the top-left corner of the field and the field's 5 mm margin is kept. Each copy is its own job with its own release, so the user changes the paper between copies. |
| F23 | Text | Privacy as for labels: the text is never logged, never shown on the display, never in a file name, and its file is deleted when the copy ends, fails or is cancelled, after a restart, or after 6 hours of waiting. The display and the log show only "Text 2/5". |
| F24 | Frame | The plotter page has a **Rahmen** button. It moves the pen (AxiDraw) or the blade (Helocut) along the outline of the job's size, with the pen or blade up, so the user sees where the job will land. Nothing is drawn or cut (section 10.1). |
| F25 | Frame | **Rahmen** can be used any number of times before **Start**. It does not use up the release key and does not start the job (section 10.1). |
| F26 | Text | The app offers a font size for the address plot: `var` (default, as now) or one of four fixed sizes (section 10.2). |
| F27 | Test square | For a waiting Helocut job the plotter page has a **Testquadrat 15 mm** button that cuts a small square at the starting point, so the knife settings can be checked before **Start**. The job stays waiting (section 10.4). |
| F28 | Test square | The first square is cut at the starting point (origin), each further one beside the previous one along the knife (the sticker's y-axis). Every cut and every **Rahmen** of the vinyl cutter starts 20 mm further along the roll (the square plus 5 mm), with or without a test square, so nothing is cut twice and **Rahmen** shows where the job will really be cut. |
| F30 | Cut | After a cut the head moves to the furthest cut position along the roll plus 10 mm, so the cut can be taken off with the roll still installed. Frame and test square return to the starting point. |
| F29 | Labels | Every label form of the app except QR-Code can send its label to the AxiDraw instead of the label printer. The Pi writes the lines with the wording of the printed label (section 9.1). |

## 6. Software configuration

The plotter is a new module in the EasyLabelPrinting program, on the same Pi.

| Part | Configuration |
| --- | --- |
| Operating system | Raspberry Pi OS Lite, as already installed |
| Job folder | `\\fablabnas\scratch\0_Printserver-Plotter` on the NAS (10.0.0.10). The Pi mounts it with `cifs-utils` at `/mnt/plotter`, using a read/write account kept in `/etc/plotter-nas.cred` (mode 600). The subfolders **Drop here Helocut**, **Drop here Axidraw**, **Waiting**, **Cutting**, **Done** and **Failed** live inside it. The last four are shared by both devices; a device's files are named `<job>_<Device>_<name>`, for example `0008_Axidraw_logo.svg`. |
| SVG conversion | Helocut: `python3-svgelements`, output as HPGL. AxiDraw: `axidraw/plot_svg.py` checks the file and rewrites it for `pyaxidraw` |
| Plotter connection | Helocut: `python3-serial`, on the USB converter. AxiDraw: `pyaxidraw` over USB |
| AxiDraw environment | Virtual environment `~/axidraw-venv` with `pyaxidraw` and `svgelements`, script `~/axidraw/plot_svg.py`, system package `libxslt1.1`. The service starts the plot as a separate process, ends it to stop, and the script releases the motors at the end |
| Service | `easylabel`, the existing service, starts with the Pi and restarts after a crash |
| PWA | <https://jonahpi.github.io/EasyLabelPrinting/>, extended by a plotter page |
| MQTT broker | `broker.hivemq.com`, encrypted. Port 8883 for the Pi, port 8884 (WebSocket) for the PWA. |

### MQTT topics

| Topic | Direction | Purpose | Status |
| --- | --- | --- | --- |
| `easylabel/data` | PWA to Pi | Label content | Exists |
| `easylabel/release` | PWA to Pi | Label release with key | Exists |
| `easylabel/status` | Pi to PWA | Label printer online or offline | Exists |
| `easyplot/release` | PWA to Pi | Job number, key, and start, cancel, frame or testsquare | New |
| `easyplot/status` | Pi to PWA | Job number and its state | New |
| `easyplot/text` | PWA to Pi | Label or text, format, copies, font and font size to draw | New |

`easyplot/text` carries `{"label_type", "data", "format": "postkarte"|"halbe"|"adress", "copies": 1..20, "font": "hand"|"norm", "fontsize": "var"|3|4|5|6, "req"}`. `label_type` and `data` are those of `easylabel/data`; a finished `"text"` instead is also accepted. `font` and `fontsize` are optional. The Pi answers on `easyplot/status` with the same `req` and `{"state": "text_queued", "jobs": [21, 22, 23]}` or `{"state": "text_rejected", "reason": "..."}`. The reason is meant for the user, for example "These characters cannot be drawn: €", "Too much text ...", "Too many text jobs are waiting" or `busy` (another text is being rendered). Each job is then released with `easyplot/release` like any other.

The topics serve both plotters, because job numbers are shared. Messages on `easyplot/release` are `{"job", "key", "action": "start"|"cancel"|"frame"|"testsquare", "req"}`. `frame` and `testsquare` are answered twice with the same `req`: `framing` or `testing`, then `framed` or `tested` (or `stopped`, `failed`). They leave the job waiting and the key valid. `cancel` while the head moves stops only that movement (`stopping`). The Pi answers on `easyplot/status` with the same `job` and `req` and a state of `released`, `cancelled`, `rejected` or `busy`. Later it publishes `done`, `failed` or `cancelled` for the job, without `req`. The key belongs to the job at the head of the queue, and the Pi creates it only when it draws that job's QR code.

### Plotter settings (`pi/config.py`)

| Setting | Starting value |
| --- | --- |
| Resolution | 40 plotter units per mm |
| Blade offset | 0.25 mm |
| Overlap on closed shapes | 1 mm |
| Test square and gap | 15 mm and 5 mm (`PLOTTER_TEST_SQUARE_MM`, `PLOTTER_TEST_GAP_MM`) |
| Park position after a cut | 10 mm beyond the furthest cut along the roll (`PLOTTER_EXIT_MM`) |
| Maximum cutting height (along the knife) | 1200 mm |
| Scale along the knife and along the roll | 1.0 each, to be calibrated |
| Direction along the knife and along the roll | Knife flipped, roll not flipped (estimate after the axis correction), to be confirmed by the "R" test |
| Port | `/dev/ttyUSB0`, to be confirmed |
| Baud rate and handshake | Read from the plotter |
| Drop folder | `Drop here Helocut` (`PLOTTER_DROP_FOLDER`) |

### AxiDraw settings (`pi/config.py`, `axidraw/plot_svg.py`)

| Setting | Value |
| --- | --- |
| Enabled | `AXIDRAW_ENABLED = True`. `False` runs the vinyl cutter alone |
| Drop folder | `Drop here Axidraw` (`AXIDRAW_DROP_FOLDER`), inside the job folder `PLOTTER_JOB_ROOT` |
| Script folder and Python | `/home/pi/axidraw` and `/home/pi/axidraw-venv/bin/python` |
| Model | AxiDraw V3 (`pyaxidraw` model 1) |
| Drawing area | 300 mm × 200 mm, measured on the fablab machine (`MAX_WIDTH_MM`, `MAX_HEIGHT_MM` in `plot_svg.py`) |
| Rotation | 90 degrees clockwise before plotting (`ROTATE_CW_DEG`) |
| Page margin | 5 mm around the drawing, because `pyaxidraw` drops edges that lie exactly on the page border |

## 7. Open actions

The handwriting feature has its own list in section 9.4.

### 7.1 Fablab: test the plotter connection

Do this first, because everything else depends on it.

- [ ] Note the baud rate, data bits, parity, handshake and command language (HPGL or DM/PL) from the plotter's menu.
- [x] Plug the converter into the Pi and check that Linux recognises it:

  ```bash
  lsusb
  ls /dev/ttyUSB*
  ```

- [x] Load scrap vinyl or a pen, set the starting point and keep hands clear. Send a 100 mm square, replacing `9600` with the plotter's baud rate:

  ```bash
  stty -F /dev/ttyUSB0 9600 cs8 -parenb -cstopb raw ixon -crtscts
  echo -n "IN;SP1;PU0,0;PD4000,0,4000,4000,0,4000,0,0;PU0,0;" > /dev/ttyUSB0
  ```

- [x] Set the plotter to offline, send the square again, then go back online. The whole square should be cut.
- [ ] Repeat the offline test with a long drawing once the SVG conversion works. If data is lost, users must set the plotter to online before they tap **Start**.

### 7.2 Fablab: other questions

- [ ] Does the plotter correct for the blade offset itself? If so, the Pi must not do it too.
- [ ] Can it report when a cut is finished? If not, the Pi estimates the time.
- [x] What is the maximum cutting size? 1200 mm along the knife (the drawing height). The roll direction has no limit.
- [ ] Which drawing programs do users have? Some save only pixel sizes, which can come out at the wrong scale.

### 7.3 Development

- [x] Clone the EasyLabelPrinting code from <https://github.com/JonahPi/EasyLabelPrinting>.
- [x] Back up the Pi's files (tar archive on `Y:\Fablab_LabelPrinter`). A full SD image has not been made.
- [x] Build the SVG conversion and check its output without cutting.
- [x] Mount the NAS folder on the Pi, create the subfolders and add the job queue. Handle a NAS that is unreachable (keep the display and label printer working, retry the mount).
- [x] Add the plotter screens to the display.
- [x] Add the plotter page to the PWA and the `easyplot/` topics.
- [x] Fix: the second cut moved only the knife and not the axes until the plotter was restarted. Cause: the trailing `SP0` in the generated HPGL. It is removed.
- [x] Ignore invisible and empty text in the SVG check instead of rejecting the file.
- [x] Add the AxiDraw: install `pyaxidraw` on the Pi, run a test plot, release the motors after a plot, add the queue, the shared QR release, the display screens and the web app wording.
- [x] One drop folder per device, with shared `Waiting`, `Cutting`, `Done` and `Failed`.
- [ ] Deploy label plotting, **Rahmen** and the test square (section 9.4, step 6).
- [ ] Cut an asymmetric shape (such as an "R") on vinyl and check the direction with both flip options set. If it comes out mirrored or turned, change `PLOTTER_FLIP_KNIFE` or `PLOTTER_FLIP_ROLL`.
- [ ] Test stopping an AxiDraw plot on the machine (delete the file from **Cutting**): the pen lifts and the motors are released.
- [ ] Watch whether a long vinyl cut blocking the AxiDraw is a problem in practice (one job at a time over both plotters).
- [ ] Run the acceptance tests with a pen or scrap vinyl.
- [ ] Fix the Pi's power supply. `vcgencmd get_throttled` reported undervoltage, the Pi dropped off the network once, and the USB-serial converter dropped out after the AxiDraw was added. Use a 5 V, 2.5 A supply or a powered USB hub.
- [ ] Decide on blade offset compensation (the Pi doesn't do it yet).
- [ ] Cut an asymmetric shape ("R") to confirm the directions (`PLOTTER_FLIP_KNIFE`, `PLOTTER_FLIP_ROLL`) after the axis correction, and calibrate the roll axis (HPGL X, the drawing's width): it cut about 2 to 2.5 % too long, and the knife axis is exact. Set `PLOTTER_ROLL_SCALE` if the plotter itself can't be corrected.

## 8. Acceptance tests

| Test | Expected result |
| --- | --- |
| 100 mm square | Measures 100 mm ± 0.5 mm on both sides |
| Letter "R" converted to a path | Correct way round, sharp corners, closed outline |
| SVG containing text | Moves to **Failed** with a reason the user understands |
| Drawing that is too high (over 1200 mm) | Moves to **Failed**, and the plotter doesn't move |
| Second file during a cut | Waits for its own release, and the first cut continues |
| File deleted from **Cutting** | Plotter stops after the data it already holds |
| Job released with the plotter offline | Waits, then is cut completely once the plotter is online |
| Pi restarted during a cut | File moves to **Failed**, and cutting doesn't resume |
| Phone on mobile data | **Start** and **Cancel** both work |
| Photo of an old QR code scanned | Nothing is cut |
| Start message without the current key | Nothing is cut |
| Label printed during a cut | Label prints, and the cut continues without a pause |
| New user with a Windows PC | Cuts a file using only the workflow steps |
| AxiDraw: 50 × 30 mm rectangle and a triangle | Right size, as on screen, pen lifts between the shapes |
| AxiDraw: two jobs one after the other, no restart | Both are drawn |
| AxiDraw: SVG containing text | Moves to **Failed** with a reason the user understands |
| AxiDraw: drawing larger than 300 × 200 mm | Moves to **Failed**, and the plotter doesn't move |
| AxiDraw: SVG with an empty or white text object (Hershey Text) | Is accepted and drawn |
| AxiDraw: file deleted from **Cutting** | Pen lifts and the motors are released |
| AxiDraw: after a finished plot | Motors are released, the plotter can be moved by hand |
| Pi restarted during an AxiDraw plot | File moves to **Failed**, and plotting doesn't resume |
| Helocut and AxiDraw job waiting at the same time | The oldest is shown with one QR code, the other follows |
| Release while the other plotter is running | Answered with `busy`, the key stays valid |
| Text: address with ä ö ü é, 4 lines, format Adressetikett | Drawn upright, starts 5 mm inside the field from the pen position, umlaut dots visible |
| Text: 3 copies | Three jobs "Text 1/3" to "Text 3/3", each needs its own release, the paper can be changed in between |
| Text: character that cannot be drawn (€) | Rejected with the character named, nothing is queued |
| Text: after the last copy, a cancel, a failure or a restart | No file with the text is left in Waiting, Cutting, Done or Failed (only a reason file) |
| Text: log and display | Show only "Text 2/5", never the text |
| Text: copy not started within 6 hours | Dropped from the queue |
| Frame: tap **Rahmen** on a waiting AxiDraw job (file and text) | Pen stays up and moves along the outline of the job's size, then back to the start. Nothing is drawn, the job stays waiting, **Start** still works with the same key |
| Frame: same on the Helocut | Blade stays up, the outline is traced, nothing is cut |
| Frame: tap **Rahmen** twice, then **Start** | Frame twice, then the job is drawn normally from the same start position |
| Frame: tap **Rahmen** while a plot is running | Answered with `busy`, the plot continues |
| Frame: message without the current key | Plotter does not move |
| Text: font size 4 mm | All capital letters are about 4 mm high, wrapped into the field. Too much text for that size is rejected with a reason, nothing is queued |
| Text: font size `var` | Same result as before this extension |
| Every label form except QR-Code, switched to Stiftplotter | Is queued, and drawn with the wording of the printed label |
| Test square on the Helocut | A closed 15 mm square at the starting point, the job stays waiting |
| Two test squares, then **Start** | The first square is at the starting point, the second beside it along the knife. The job starts 20 mm further along the roll and touches neither. **Rahmen** (before or after the squares) shows the same 20 mm shifted position |
| Home page of the app | A button "QR-Code scannen & Auftrag freigeben" opens the in-app camera. After a release (label printer or plotter), "Nächsten QR-Code scannen" and "Zur Startseite" appear, so the phone's camera app is not needed |
| After a cut | The head stands 10 mm beyond the furthest cut along the roll, and the cut can be removed with the roll installed |
| Test square, then change pressure at the plotter (offline, then online) | The starting point is unchanged, so the next square lies beside the last one |
| **Anhalten** with the Helocut offline during a test square | The page says stopped, the job is still waiting |
| A file named `Axidraw_logo.svg` in `Drop here Helocut` | Stays in the Helocut queue and is not taken over by the AxiDraw |

## 9. Handwriting text plot

Every label form of the app except **QR-Code** has a switch **Etikettendrucker** / **Stiftplotter**. With **Stiftplotter** the user also picks a paper format, a font (handwriting or Normschrift ISO 3098), a font size and the number of copies, and the AxiDraw writes the label instead of it being printed. The label types are Freitext, the landscape labels, Privates Material, Filament and 3D Print Pickup.

### 9.1 Decisions

| Topic | Decision |
| --- | --- |
| Position | The text always starts at the pen's current position. For an address label the user puts the pen on the top-left corner of the address field. The field's top-left corner is the pen position, with a 5 mm margin inside it. |
| Formats | Postkarte 148 × 105 mm, Halbe Postkarte 148 × 52 mm, Adressetikett 74 × 52 mm (a quarter post card, the most used one). The biggest is a post card. |
| Copies | 1 to 20. Every copy is its own job with its own release (QR code and **Start**), so the user changes the paper and confirms by releasing the next one. |
| Privacy | As for labels: no retention, no text in logs, on the display or in file names (F23). The text travels over the public MQTT broker like label content. |
| Font | Handwriting: Hershey single-line script `cursive` (package `hershey-fonts`, MIT). Normschrift: NormStroke, ISO 3098 type B (CC0, `axidraw/fonts/`). Both copied from EasyLabelPrivate; keep the two `handwriting.py` copies in step. |
| Characters | Latin letters, digits and punctuation. Hershey has no umlauts or accents, so ä ö ü Ä Ö Ü é è ê à â ç ë ï are composed from the letter plus dots or strokes. ß is written `ss`. The € sign and other missing characters are rejected by name. The hyphen is shortened to half (`HYPHEN_SCALE`), because the font's is a long dash. |
| Size | `var` (default): the largest size that fits the field, about 8 to 2.5 mm capitals. Or exactly 3, 4, 5 or 6 mm, rejected if the text does not fit. Long lines wrap at spaces. At most 12 lines and 600 characters. |

### 9.2 How it works

1. The app sends `easyplot/text` (section 6). `pi/plotter/textjobs.py` checks it (limits, one render at a time).
2. `HandwritingRenderer` (`pi/plotter/axidraw_out.py`) runs `axidraw/handwriting.py` in `~/axidraw-venv`. The text goes in on stdin, an SVG comes out, and exit code 2 means a rejection with a message for the user.
3. The SVG has the size of the field and the root attribute `data-pen-frame="WxH"`. `axidraw/plot_svg.py` then treats the SVG's origin as the pen position and keeps the drawing's place inside the field (without the attribute it moves the drawing to the corner as before). A drawing that does not fit its frame is rejected.
4. `JobQueue.submit_text` puts one waiting job per copy into the AxiDraw queue, named `NNNN_Axidraw_text~2of5.svg`. The display, the log and `waiting()` show "Text 2/5". The file is deleted when the copy ends (see F23).
5. The user releases each copy with the QR code as for any other AxiDraw job.

### 9.3 Settings (`pi/config.py`)

| Setting | Value |
| --- | --- |
| `AXIDRAW_TEXT_ENABLED` | `True`. Turns off the `easyplot/text` handler |
| `AXIDRAW_TEXT_FORMATS` | `("postkarte", "halbe", "adress")`. The sizes themselves are in `axidraw/handwriting.py` (`FORMATS`) |
| `AXIDRAW_TEXT_MAX_CHARS`, `_MAX_COPIES`, `_MAX_WAITING` | 600, 20, 20 waiting text jobs in total |
| `AXIDRAW_TEXT_KEEP_HOURS` | 6. A text nobody started is dropped after this long |

### 9.4 Status and next steps (pick up here)

| Step | What | Status |
| --- | --- | --- |
| 1 | Font test, umlauts and accents composed, font chosen | Done |
| 2 | `axidraw/handwriting.py` with tests (`axidraw/test_handwriting.py`) | Done. A real plot of the sample address on the home AxiDraw came out right (position, size, umlauts); the hyphen was then halved |
| 3 | Fixed frame `data-pen-frame` in `axidraw/plot_svg.py` (`axidraw/test_plot_svg.py`) | Done and plotted |
| 4 | Pi side: `textjobs.py`, private text jobs in `jobqueue.py`, `HandwritingRenderer`, config, `main.py`, tests | Done, pushed (commits 5eac61e and e896cbb). Run end to end on the home Pi with a stand-in plotter. Not yet tried through MQTT |
| 5 | PWA: output switch on the label forms, plot options, **Rahmen** and test square on the plotter page (`docs/app.js`, `style.css`, `sw.js` cache v13) | Done, checked in a headless browser against a fake broker. Not published |
| 6 | Deploy to the fablab Pi, publish the app, put the wiki pages online, test through MQTT with a real phone | **Next** |

**For step 6 (deploy), Pi first, then the app.** An old Pi ignores **Rahmen** and the test square.

- The AxiDraw venv on the fablab Pi needs `hershey-fonts` (`~/axidraw-venv/bin/pip install hershey-fonts`). The permission classifier blocks installing downloaded packages, so the user runs it themselves.
- Copy `axidraw/plot_svg.py`, `axidraw/handwriting.py` and `axidraw/fonts/` to `/home/pi/axidraw/`, deploy `pi/` and restart `easylabel` (as in the earlier deploys, with a backup).
- Run the tests on the Pi: in the `axidraw` folder `~/axidraw-venv/bin/python -m unittest test_handwriting test_plot_svg`. The handwriting tests did not run on the PC (no `hershey-fonts`), and the home Pi was not reachable.
- Copy `docs/app.js`, `docs/style.css` and `docs/sw.js` to the `EasyLabelPrinting` repository (local clone `C:\Users\bernd\Documents\0-Github\EasyLabelPrinting`) and push; ask the user first.

**Testing:**
- PC, from the `pi` folder: `python -m unittest plotter.test_svg_to_hpgl plotter.test_jobqueue plotter.test_screens plotter.test_controller plotter.test_group plotter.test_axidraw_out plotter.test_textjobs plotter.test_headmoves` (90 tests).
- Home test Pi `pi@192.168.11.200` (AxiDraw connected): `~/axidraw-venv` has `pyaxidraw`, `svgelements` and `hershey-fonts`.
- A real plot: `~/axidraw-venv/bin/python -I ~/axidraw/plot_svg.py file.svg`, only with paper and pen loaded and the user's go-ahead. Never plot without it.

**Possible later:** other formats (envelope).

## 10. Frame preview, font, font size and test square

Built on 2026-12-11, not yet tried on the fablab machines.

### 10.1 Frame ("Rahmen")

The user places paper or vinyl by eye and only sees where the job lands once it is drawn or cut. **Rahmen**, on the page the QR code opens, moves the head along the outline of the job with the pen or blade up.

| Topic | Behaviour |
| --- | --- |
| Size of the frame | File job: the drawing's bounding box. Text job: the field of the chosen format. Rotated, flipped and scaled like the real job |
| Repeat | Any number of times. The job stays waiting, the key stays valid and its 5 minutes start again |
| Safety | Only with the waiting job's current key, never while a job runs (`busy`). **Anhalten** or deleting the file from **Waiting** stops the movement |
| Display | "Frame", the job number and a hint to set the cutter online |
| AxiDraw | `plot_svg.py --frame`: pen-down height set equal to pen-up, outline 0.1 mm inside the field (`pyaxidraw` drops edges on the page border). Its helper file goes to a temp folder, never into the job folder |
| Helocut | `svg_to_hpgl.frame()`: `PU` moves only, no `PD`. After a test square the frame is shifted like the job |

### 10.2 Font size

`var` (default) or a capital height of 3, 4, 5 or 6 mm (`AXIDRAW_TEXT_FONT_SIZES`). A fixed size that does not fit is rejected, never shrunk. The app remembers the last choice on the phone.

### 10.3 Font selection

**Handschrift** (default) or **Normschrift** (ISO 3098), `AXIDRAW_TEXT_FONTS`.

### 10.4 Test square (Helocut)

**Testquadrat 15 mm** cuts a closed square at the starting point so the user can check pressure and blade depth before **Start**.

- The first square is cut at the starting point, each further one 20 mm further along the knife (the sticker's y-axis), in a row. A first version put the squares at a negative roll position; the Helocut then moved wildly, so no negative coordinate is sent.
- Every cut and **Rahmen** start 20 mm further along the roll (the sticker's x-axis): the square plus a 5 mm gap. The shift is always applied, so **Rahmen** matches the cut even if it is run before the test squares. The starting point on the plotter stays as it is.
- The row belongs to the plotter, not to the job: if the tested job is cancelled, the next one is still shifted. It restarts when a cut starts, and is lost when the service restarts.
- After a cut the head goes to the furthest cut position along the roll plus 10 mm (the knife at its start), so the roll has moved the cut out of the way and it can be taken off with the roll installed. The user sets a new starting point for the next job.
- "Sent" means the data has reached the converter. The plotter may still be cutting, or be waiting to go online.

### 10.5 Open points

- [ ] Check on the Helocut that the squares and the shifted job do not overlap, that the squares are not hidden by the housing, that the starting point survives going offline to change pressure and online again, and that the head parks 10 mm beyond the cut.
- [ ] Check that **Rahmen** on the Helocut never lowers the blade (first on scrap material).
- [ ] Try the font sizes and Normschrift on the fablab AxiDraw.

### 10.6 Speed, pressure and origin: results on the Helocut (2026-12-13)

- **Speed and pressure** can only be set on the panel, in online mode. The plotter ignored `VS` and `FS` (HPGL) and `V` and `BP` (DM/PL). On **Start** the app recommends 75 mm/s and 100 g.
- **Origin** has to be set on the plotter. A test square sent with `PR` came out as an open triangle: the steps were read as absolute positions.
- **Open:** `pi/plotter/probe.py --pr 1`, `--pr 2` (other ways to send relative moves, blade up) and `--where` (whether the plotter reports its position) could still allow starting at the head without setting the origin.
