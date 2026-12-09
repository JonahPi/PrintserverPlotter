# FSD: Plotter and Label Server (Helocut and AxiDraw)

**Date:** 2026-12-08
**Status:** Both plotters work end to end on the Pi: file on the NAS, QR code on the display, release from a phone, cut (Helocut) or plot (AxiDraw). Still open: the direction test cut and calibration of the Helocut, blade offset, the Pi's power supply, and the acceptance tests in section 8.

**Work in progress: handwriting text plot** (an address or short text typed in the app, drawn on the AxiDraw; section 9). The renderer and the Pi side are built, tested and pushed. The app page (step 5), the deploy to the fablab Pi and the documentation (step 6) are not done. **Pick up at section 9.4.**

**Planned extension: frame preview ("Rahmen") and font size choice** (section 10). Plan only, nothing is built yet.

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

The drawing is turned by 90 degrees onto the plotter. Its height runs along the knife, and its width runs along the roll. The plotter's sticker calls the roll movement the x-axis and the knife the y-axis. HPGL uses the opposite naming: its X is the knife and its Y is the roll movement. The code and `pi/config.py` use the names *knife* and *roll* to avoid the confusion.

The first test cut came out turned 90 degrees counterclockwise, so both direction options (`PLOTTER_FLIP_KNIFE` and `PLOTTER_FLIP_ROLL`) are set. That turns the output by 180 degrees: it now comes out turned 90 degrees clockwise, and the vinyl is turned by hand to read it. The check with an asymmetric shape (section 7.3) is still open.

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
| `easyplot/release` | PWA to Pi | Job number, key, and start, cancel or frame (planned, section 10.1) | New |
| `easyplot/status` | Pi to PWA | Job number and its state | New |
| `easyplot/text` | PWA to Pi | Text, format, copies and font size to draw | New, Pi side done. `fontsize` planned (section 10.2) |

`easyplot/text` carries `{"text", "format": "postkarte"|"halbe"|"adress", "copies": 1..20, "req"}`. The Pi answers on `easyplot/status` with the same `req` and `{"state": "text_queued", "jobs": [21, 22, 23]}` or `{"state": "text_rejected", "reason": "..."}`. The reason is meant for the user, for example "These characters cannot be drawn: €", "Too much text ...", "Too many text jobs are waiting" or `busy` (another text is being rendered). Each job is then released with `easyplot/release` like any other.

The topics serve both plotters, because job numbers are shared. Messages on `easyplot/release` are `{"job", "key", "action": "start"|"cancel", "req"}`. The Pi answers on `easyplot/status` with the same `job` and `req` and a state of `released`, `cancelled`, `rejected` or `busy`. Later it publishes `done`, `failed` or `cancelled` for the job, without `req`. The key belongs to the job at the head of the queue, and the Pi creates it only when it draws that job's QR code.

### Plotter settings (`pi/config.py`)

| Setting | Starting value |
| --- | --- |
| Resolution | 40 plotter units per mm |
| Blade offset | 0.25 mm |
| Overlap on closed shapes | 1 mm |
| Maximum cutting height (along the knife) | 1200 mm |
| Scale along the knife and along the roll | 1.0 each, to be calibrated |
| Direction along the knife and along the roll | Both flipped (after the first test cut came out turned 90 degrees counterclockwise), to be confirmed by the "R" test |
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
- [ ] Handwriting text plot: finish steps 5 and 6 (section 9.4).
- [ ] Cut an asymmetric shape (such as an "R") on vinyl and check the direction with both flip options set. If it comes out mirrored or turned, change `PLOTTER_FLIP_KNIFE` or `PLOTTER_FLIP_ROLL`.
- [ ] Test stopping an AxiDraw plot on the machine (delete the file from **Cutting**): the pen lifts and the motors are released.
- [ ] Watch whether a long vinyl cut blocking the AxiDraw is a problem in practice (one job at a time over both plotters).
- [ ] Run the acceptance tests with a pen or scrap vinyl.
- [ ] Calibrate the plotter along the knife (it cuts about 2 to 2.5 % too long; the roll axis is exact). Then set `PLOTTER_KNIFE_SCALE` if the plotter itself can't be corrected.
- [ ] Fix the Pi's power supply. `vcgencmd get_throttled` reported undervoltage, the Pi dropped off the network once, and the USB-serial converter dropped out after the AxiDraw was added. Use a 5 V, 2.5 A supply or a powered USB hub.
- [ ] Decide on blade offset compensation (the Pi doesn't do it yet).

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
| A file named `Axidraw_logo.svg` in `Drop here Helocut` | Stays in the Helocut queue and is not taken over by the AxiDraw |

## 9. Handwriting text plot

Idea: in the label printer app a user types an address or a few lines, picks a paper format and the number of copies, and the AxiDraw writes it in handwriting instead of a label being printed.

### 9.1 Decisions

| Topic | Decision |
| --- | --- |
| Position | The text always starts at the pen's current position. For an address label the user puts the pen on the top-left corner of the address field. The field's top-left corner is the pen position, with a 5 mm margin inside it. |
| Formats | Postkarte 148 × 105 mm, Halbe Postkarte 148 × 52 mm, Adressetikett 74 × 52 mm (a quarter post card, the most used one). The biggest is a post card. |
| Copies | 1 to 20. Every copy is its own job with its own release (QR code and **Start**), so the user changes the paper and confirms by releasing the next one. |
| Privacy | As for labels: no retention, no text in logs, on the display or in file names (F23). The text travels over the public MQTT broker like label content. |
| Font | Hershey single-line script `cursive` (package `hershey-fonts`, MIT). Compared with `scripts` (hollow, doubled strokes) and `scriptc` (too wide). |
| Characters | Latin letters, digits and punctuation. Hershey has no umlauts or accents, so ä ö ü Ä Ö Ü é è ê à â ç ë ï are composed from the letter plus dots or strokes. ß is written `ss`. The € sign and other missing characters are rejected by name. The hyphen is shortened to half (`HYPHEN_SCALE`), because the font's is a long dash. |
| Size | The largest size that fits the field, between about 8 mm and 2.5 mm capital letters. Long lines wrap at spaces. At most 12 lines and 600 characters. |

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
| 5 | PWA: a button, a page with text field, format and copies, the `easyplot/text` message, showing `text_queued` and `text_rejected`, then the QR flow per copy (`docs/app.js`, `docs/sw.js`, copy to the EasyLabelPrinting repo, raise the service worker cache version) | **Next** |
| 6 | Deploy to the fablab Pi, update README, the wiki page and these acceptance tests, test through MQTT with a real phone | Open |

**For step 5:**
- The PWA's plotter page is `showPlotterPage(job, key, dev)` in `docs/app.js`. A job's QR URL is `?plotter=1&job=N&key=K[&dev=axidraw]`. After `text_queued` the app should tell the user that each copy is released by the QR code on the display and that the pen goes on the top-left corner of the field.
- Offer the formats with their sizes, copies 1 to 20, and show the rejection reasons as received. Do not store the text in the app after sending.
- The published app lives in the separate repo `JonahPi/EasyLabelPrinting` (local clone `C:\Users\bernd\Documents\0-Github\EasyLabelPrinting`). Copy `docs/` there and push; ask the user first.

**For step 6 (deploy):**
- The AxiDraw venv on the fablab Pi needs `hershey-fonts` (`~/axidraw-venv/bin/pip install hershey-fonts`). The permission classifier blocks installing downloaded packages, so the user runs it themselves.
- Copy `axidraw/plot_svg.py` and `axidraw/handwriting.py` to `/home/pi/axidraw/`, deploy `pi/` and restart `easylabel` (as in the earlier deploys, with a backup).

**Testing:**
- PC, from the `pi` folder: `python -m unittest plotter.test_svg_to_hpgl plotter.test_jobqueue plotter.test_screens plotter.test_controller plotter.test_group plotter.test_axidraw_out plotter.test_textjobs` (68 tests).
- Home test Pi `pi@192.168.11.200` (AxiDraw connected): `~/axidraw-venv` has `pyaxidraw`, `svgelements` and `hershey-fonts`; `~/handwriting-test/` holds copies of `handwriting.py` and its tests; `~/step4-test/` holds a copy of `pi/plotter` and `e2e_text.py`. In the `axidraw` folder: `~/axidraw-venv/bin/python -m unittest test_handwriting test_plot_svg`. The home Pi's system Python lacks `svgelements`, `qrcode` and `PIL`, so run the end-to-end script in the venv with stubs for the last two (`PYTHONPATH=stubs`).
- A real plot: `~/axidraw-venv/bin/python -I ~/axidraw/plot_svg.py file.svg`, only with paper and pen loaded and the user's go-ahead. Never plot without it.

**Open points for the feature:**
- Try the `easyplot/text` message through the real broker from the app (step 5).
- The PC repo and the home Pi both have the same code, but only the repo is the reference. The fablab Pi has none of the handwriting code yet.
- Possible later: a choice of handwriting font or other formats.

## 10. Planned extension: frame preview and font size

Both changes are in the app's plotter screens and are planned only. Open the questions in section 10.3 before building.

### 10.1 Frame ("Rahmen")

Problem: the user places paper or vinyl by eye and only sees where the drawing lands once it is drawn. A frame preview lets the user check the position first, without a mark.

| Topic | Decision |
| --- | --- |
| Button | **Rahmen**, on the plotter page that the QR code opens (next to **Start** and **Cancel**), for a waiting file job and for each copy of a text job. After a text has been queued the same button is offered |
| Action | The pen or blade stays **up** the whole time. The head starts at its current position (the job's start point), moves along the four sides of the rectangle of the job's size, and returns to the start. On the AxiDraw the motors are released afterwards (F19), so the paper can still be moved by hand |
| Size of the frame | File job: the size of the drawing as on screen (the size shown on the display), after the same rotation as the real plot. Text job: the field of the chosen format (74 × 52, 148 × 52 or 148 × 105 mm), because the text starts 5 mm inside it |
| Repeat | Any number of times. The frame does not use up the key, does not change the job's state and does not start it. The job stays waiting, and **Start** still works afterwards |
| Safety | Same as **Start**: only with the waiting job's current key, never while a job runs (answered with `busy`). Pen and blade never go down, so no pressure setting is needed. It is not queued: a second request while the frame is moving is answered with `busy` |
| Display | Shows "Rahmen" and the job number while the head moves, then the waiting screen again |

Implementation sketch:

- **Message.** `easyplot/release` gets a third action `"frame"` with the same `{"job", "key", "req"}`. The Pi answers with `framing` when it begins and `framed` when it ends (`rejected` or `busy` as for **Start**). The job stays at the head of the queue and the QR key stays valid.
- **AxiDraw.** `axidraw/plot_svg.py` gets a `--frame` option. It builds the outline from the job's size (for a text job the `data-pen-frame`), applies `ROTATE_CW_DEG` and the page margin exactly as for a plot, and moves the pen up along it with `pyaxidraw` (`pen_up` and `move`), then releases the motors. It is started as a separate process like a plot, so it can be ended to stop it.
- **Helocut.** `svg_to_hpgl` gets a frame mode that writes only `PU` moves along the outline, with the same axes, flips, scale and start point as a cut. Written without `PD`, so the blade does not go down.
- **PWA.** `docs/app.js` adds the button to `showPlotterPage` and the text page, sends the `frame` action, and shows "Rahmen wird gefahren ..." until `framed`. **Start** and **Cancel** stay usable except while the head moves.
- **Pi.** `main.py` and the controller handle the action. A frame counts as a running job for the `busy` check, but does not move the file out of **Waiting**.

### 10.2 Font size for the address plot

Today the text always uses the largest size that fits the field (about 8 mm down to 2.5 mm capital letters). That is kept as the default.

| Topic | Decision |
| --- | --- |
| Choice | A selection on the text page, next to format and copies: **var** (default), then four fixed sizes |
| `var` | Variable: the largest size that fits, as implemented now |
| Fixed sizes | Capital letter height 3, 4, 5 and 6 mm (to be confirmed with a test plot on the AxiDraw). The size is the same for all lines of the text |
| Layout | Line spacing and width follow from the size. Long lines wrap at spaces as now. Margin stays 5 mm |
| Does not fit | A fixed size that needs more room than the field offers is rejected with a reason that names the size, for example "Too much text for 5 mm. Choose a smaller size or `var`". The text is never shrunk silently, and nothing is queued |
| Limits | 12 lines and 600 characters as before |
| Privacy | Unchanged (F23). The size is not secret, but the log still shows only "Text 2/5" |

Implementation sketch:

- **Message.** `easyplot/text` gets `"fontsize": "var" | 3 | 4 | 5 | 6`. A missing value means `var`, so older apps keep working. Anything else is answered with `text_rejected`.
- **Pi.** `textjobs.py` checks the value and passes it on to `axidraw/handwriting.py`, which gets a `--size` argument next to the format. With `var` the existing fit routine runs. With a number it uses that size and exits with code 2 and a message if the text does not fit.
- **PWA.** `docs/app.js` adds the selection (default `var`), sends `fontsize` and shows the rejection reason as received. Config: `AXIDRAW_TEXT_FONT_SIZES = (3, 4, 5, 6)`.
- **Tests.** Extend `axidraw/test_handwriting.py` (each size gives the right capital height, too much text is rejected, `var` is unchanged) and `plotter.test_textjobs` (valid and invalid `fontsize`).

### 10.3 Font selection
Next to the script - font, the user shall also be able to select "Normschrift" according to EN ISO 3098 to print text on the Axidraw.

### 10.4 Open questions

- [ ] Are 3, 4, 5 and 6 mm the right fixed sizes? Check with a test plot on the AxiDraw.
- [ ] Should the frame for a file job have a small tolerance (for example 0 mm) or exactly the drawing's bounding box? The plan uses exactly the bounding box.
- [ ] Should the frame also be available directly after the app sends the text, before the first QR scan? The plan says no: it needs the key from the QR code, as everything else.

### 10.5 Steps

| Step | What | Status |
| --- | --- | --- |
| 1 | Pi: `frame` action, AxiDraw `--frame` and Helocut frame mode, with tests (no pen down) | Open |
| 2 | Pi and `handwriting.py`: `fontsize` with the fixed sizes, tests | Open |
| 3 | PWA: **Rahmen** button, font size selection | Open |
| 4 | Deploy with step 6 of section 9.4, then test on the machine with the acceptance tests of section 8 | Open |
