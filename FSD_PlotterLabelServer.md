# FSD: Plotter and Label Server (Helocut and AxiDraw)

**Date:** 2026-12-16
**Status:** Both plotters are in use on the fablab Pi, and the app is published. The latest changes are not yet deployed (section 8.1).

**Working on this without earlier knowledge? Read appendix A (handover) first.**

[TOC]

## 1. Introduction

### 1.1 Purpose

Fablab users cut vinyl or draw with a pen by copying an SVG file into the network folder of the plotter from a fablab computer or laptop. A Raspberry Pi checks the file and shows a QR code on its e-paper display. Scanning the code with a phone and tapping **Start** releases the job to the Helocut HSP-1360 (vinyl cutter) or the AxiDraw V3 (pen plotter). Both machines are free to use.

The plotters are further devices in the existing EasyLabelPrinting system. The label printer and both plotters share one Raspberry Pi 2 B, the display, the web app (PWA) and the MQTT broker.

### 1.2 Decisions

| Topic | Decision | Reason |
| --- | --- | --- |
| Raspberry Pi | Label printer's Pi 2 B | It stands next to the plotter and has free USB ports |
| Inkcut | Not used | It needs someone to operate it on screen |
| Placing a job | Folder on the fablab NAS | Fablab computers already reach the NAS, and users install nothing |
| Releasing a job | QR code and phone | Proves that someone is standing at the plotter |
| Phone connection | Public MQTT broker | The phone can be on any network, including mobile data |
| AxiDraw software | `pyaxidraw` in its own virtual environment, started as a separate process | Keeps its libraries out of the label printer's Python, and a plot can be stopped by ending the process |
| Several plotters | One queue per device behind one release and one QR code | The display and the app stay as they are |
| One job at a time | A second release while either plotter is busy is answered with `busy` | One display and one QR code. A long vinyl cut blocks the AxiDraw until it is done |
| Folders | One drop folder per device, shared `Waiting`, `Cutting`, `Done` and `Failed` | Users choose the plotter by where they drop the file |
| Text from the app | Rendered on the Pi in the AxiDraw environment, one job per copy | Hershey fonts are only there, and every copy needs its own release so the user can change the paper |
| Speed and pressure of the cutter | Set on the plotter's panel; the app only recommends values | The plotter ignores values sent by the Pi (appendix A.2) |

## 2. Use cases

Nothing is cut or drawn until someone at the plotter scans the code on the display.

### 2.1 Cut a file (Helocut)

1. Open `\\fablabnas\scratch\0_Printserver-Plotter` on a fablab computer and copy the SVG into **Drop here Helocut**.
2. Load the vinyl and set the starting point on the plotter: offline, move with the arrows, coordinate key (this also goes back online).
3. Check the job on the display and scan the QR code with a phone.
4. Optional: **Testquadrat 15 mm** (2.4) and **Rahmen** (2.3).
5. Tap **Start**. The app recommends 75 mm/s and 75 g, to be set on the panel, and asks to confirm.
6. The display shows "Data processing, please wait", then the progress. The plotter has to be online.
7. After the cut the head parks beyond the drawing, so it can be taken off with the roll installed.

### 2.2 Plot a file (AxiDraw)

1. Copy the SVG into **Drop here Axidraw**.
2. Load paper and pen and move the pen by hand to the home corner (top left).
3. Scan the QR code and tap **Start**. It plots at once.
4. When it has finished, the pen lifts and the motors are released.

### 2.3 Check where the job will land (Rahmen)

**Rahmen** moves the head along the outline of the job with the pen or blade up. It can be repeated; the job stays waiting.

### 2.4 Check the knife settings (test square)

**Testquadrat 15 mm** cuts a small square at the starting point. If it doesn't weed cleanly, change pressure or blade and repeat; the next square is cut beside it.

### 2.5 Write a label with the pen plotter

1. In the app, open any label form except **QR-Code** and switch to **Stiftplotter**.
2. Choose paper format, font, font size and number of copies, and send.
3. For each copy: put the paper in, move the pen to the top-left corner of the field, scan the QR code and tap **Start**.

### 2.6 Stop or cancel

- Before **Start**: **Abbrechen** in the app.
- While the head moves for Rahmen or a test square: **Anhalten** in the app.
- During a job: delete the file from **Cutting**. The AxiDraw then lifts the pen and releases the motors. For the Helocut, also press **Pause** on the plotter.

### 2.7 Job flow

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

## 3. Requirements

### 3.1 Files and jobs

| ID | Area | Requirement |
| --- | --- | --- |
| F1 | Pickup | Check a file only after it has finished copying. |
| F2 | Size | Cut at the real size stored in the SVG. If it has only pixel sizes, assume 96 pixels per inch. |
| F3 | Content | Cut or draw the path of every visible shape. Ignore colour and line thickness. |
| F4 | Content | Reject files that contain text, images or clipping masks (the AxiDraw: text and images). The reason file tells the user to convert text to paths. Text that draws nothing is ignored: no characters, `display:none`, `visibility:hidden`, for the AxiDraw white or unfilled text (the original left by Inkscape's Hershey Text extension), and for the cutter a text that is already in the file as a path (Inkscape keeps its string as `aria-label` on the path). |
| F8 | Queue | Queue further files in order of arrival, over both plotters. Each one needs its own release. |
| F17 | Clean-up | Delete files from **Done** and **Failed** after 7 days. |
| F20 | Devices | One drop folder and one queue per plotter, one release and one QR code for both. Job numbers are shared. Show the oldest waiting job. Run only one job at a time: a release while one runs is answered with `busy`. Each queue handles only its own files, also after a restart. |

### 3.2 Release, safety and display

| ID | Area | Requirement |
| --- | --- | --- |
| F9 | Release | Cut only after someone scans the job's QR code and taps **Start**. |
| F10 | Security | Accept **Start** and **Cancel** only with the waiting job's current key. |
| F11 | Plotter offline | Hold a released file and start it as soon as the plotter is online. |
| F12 | Stop | Stop sending data when the file is deleted from **Cutting**, then lift the blade. |
| F13 | Restart | After a power cut, move any released file to **Failed**. Never resume a cut. |
| F14 | No connection | If the internet or the broker is down, keep jobs waiting and show it on the display. A running cut continues. |
| F15 | Display | Show the next job, progress and errors on the e-paper display. |
| F16 | Label printer | Label printing keeps working during a cut. |

### 3.3 Vinyl cutter

| ID | Area | Requirement |
| --- | --- | --- |
| F5 | Height | Reject drawings higher than 1200 mm. The height runs along the knife. The width runs along the roll and has no limit. |
| F6 | Position | Start the drawing relative to the starting point set on the plotter, without empty margins. |
| F7 | Quality | Cut inner shapes before outer ones and overlap the ends of closed shapes. Correct for the blade offset (not implemented yet). |
| F27 | Test square | For a waiting job the plotter page has a **Testquadrat 15 mm** button that cuts a small square at the starting point. The job stays waiting. |
| F28 | Test square | The first square is at the starting point, each further one beside it along the knife. Every cut and every **Rahmen** starts 20 mm further along the roll (square plus 5 mm), with or without a test square. |
| F30 | Cut | After a cut the head moves to the furthest cut position along the roll plus 10 mm. Frame and test square return to the starting point. |

### 3.4 Pen plotter

| ID | Area | Requirement |
| --- | --- | --- |
| F18 | Area | Draw within 300 mm × 200 mm (width × height as on screen). Reject larger drawings. Start at the home corner without empty margin. |
| F19 | Motors | After every plot, also after an error or a stop, lift the pen and release the motors. |

### 3.5 Frame preview

| ID | Area | Requirement |
| --- | --- | --- |
| F24 | Frame | **Rahmen** moves the pen or blade, lifted, along the outline of the job's size. Nothing is drawn or cut. |
| F25 | Frame | **Rahmen** can be used any number of times before **Start**. It does not use up the release key and does not start the job. |

### 3.6 Labels and text on the pen plotter

| ID | Area | Requirement |
| --- | --- | --- |
| F21 | Text | The Pi accepts text typed in the app on `easyplot/text` and draws it on the AxiDraw, in one of the formats of section 6.5. |
| F22 | Text | The text starts at the pen's position: the pen sits on the top-left corner of the field and a 5 mm margin is kept. Each copy is its own job with its own release. |
| F23 | Privacy | The text is never logged, shown on the display or used in a file name. Its file is deleted when the copy ends, fails or is cancelled, after a restart, or after 6 hours of waiting. Display and log show only "Text 2/5". |
| F26 | Font size | `var` (default) or one of four fixed sizes. |
| F29 | Labels | Every label form except QR-Code can send its label to the AxiDraw, with the wording of the printed label. |

## 4. Architecture

### 4.1 Components

```mermaid
flowchart LR
    user["Fablab computer"] -- "copies SVG" --> nas[("NAS 10.0.0.10<br/>Drop here Helocut / Axidraw<br/>Waiting, Cutting, Done, Failed")]
    phone["Phone: web app (PWA)<br/>GitHub Pages"]
    broker{{"MQTT broker<br/>broker.hivemq.com"}}

    subgraph pi["Raspberry Pi 2 B, service easylabel"]
        main["main.py<br/>wiring, threads, display"]
        mqttc["mqtt_client.py"]
        ctl["controller.py<br/>one-time key, release, screens"]
        group["group.py<br/>one job at a time"]
        queue["jobqueue.py<br/>one queue per plotter"]
        hpgl["svg_to_hpgl.py"]
        serial["serial_out.py"]
        axi["axidraw_out.py"]
        text["textjobs.py"]
        label["printer.py (labels)"]
        venv["~/axidraw: plot_svg.py, handwriting.py<br/>own venv, separate process"]
    end

    nas <-- "CIFS mount /mnt/plotter" --> queue
    phone <-- "TLS WebSocket 8884" --> broker
    broker <-- "TLS 8883" --> mqttc
    mqttc --> main
    main --> label
    main --> ctl
    main --> text
    ctl --> group --> queue
    text --> queue
    text --> venv
    queue --> hpgl --> serial
    queue --> axi --> venv
    serial -- "/dev/ttyUSB0, 9600 8N1, XON/XOFF" --> helo["Helocut HSP-1360"]
    venv -- "USB /dev/ttyACM0" --> pen["AxiDraw V3"]
    ctl -- "screens.py" --> epaper["E-paper 200 x 200"]
    label -- "USB" --> brother["Brother QL-820NWB"]
```

### 4.2 A release, step by step

```mermaid
sequenceDiagram
    participant N as NAS folder
    participant P as Pi
    participant D as E-paper
    participant A as Phone app
    participant M as Plotter
    N->>P: new SVG (polled every 2 s, unchanged for 3 s)
    P->>N: check, move to Waiting with job number
    P->>D: QR code with job number and one-time key
    A->>P: easyplot/release start, job, key, req
    P->>A: easyplot/status released, same req
    P->>N: move to Cutting
    P->>D: "Data processing, please wait", then progress
    P->>M: HPGL (cutter) or plot_svg.py (AxiDraw)
    P->>N: move to Done or Failed
    P->>A: easyplot/status done or failed
```

### 4.3 Job folders

`\\fablabnas\scratch\0_Printserver-Plotter` on the NAS holds **Drop here Helocut**, **Drop here Axidraw**, **Waiting**, **Cutting**, **Done** and **Failed**. A device's files are named `<job>_<Device>_<name>`, for example `0008_Axidraw_logo.svg`. A failed job gets a reason file.

### 4.4 Release security

A public broker lets anyone read and send messages, so:

- Each QR code contains a random key. It works once and expires after 5 minutes.
- The Pi ignores messages without the current key.
- Opening the link never starts the blade. The user has to tap **Start**.
- File names and drawings never go through the broker. Text typed in the app does, like label content.
- The app confirms an action only after the Pi has replied.

### 4.5 MQTT topics

| Topic | Direction | Purpose |
| --- | --- | --- |
| `easylabel/data` | PWA to Pi | Label content |
| `easylabel/release` | PWA to Pi | Label release with key |
| `easylabel/status` | Pi to PWA | Label printer online or offline |
| `easyplot/release` | PWA to Pi | `{"job", "key", "action": "start"\|"cancel"\|"frame"\|"testsquare", "req"}` |
| `easyplot/status` | Pi to PWA | Job number and its state |
| `easyplot/text` | PWA to Pi | Label or text to draw |

**Release replies** carry the same `job` and `req`: `released`, `cancelled`, `rejected` or `busy`. `frame` and `testsquare` are answered twice: `framing` or `testing`, then `framed` or `tested` (or `stopped`, `failed`). `cancel` while the head moves stops only that movement (`stopping`). Later the Pi publishes `done`, `failed` or `cancelled` without `req`.

**`easyplot/text`** carries `{"label_type", "data", "format": "postkarte"|"halbe"|"adress", "copies": 1..20, "font": "hand"|"norm", "fontsize": "var"|3|4|5|6, "req"}`. A finished `"text"` is also accepted instead of `label_type` and `data`. The reply is `{"state": "text_queued", "jobs": [21, 22]}` or `{"state": "text_rejected", "reason": "..."}`; the reason is meant for the user.

### 4.6 Display states

Waiting labels come first because they print in seconds.

| State | Display shows |
| --- | --- |
| Ready | "Ready", the folder address and both drop folders |
| Job waiting | Job number, `[Helocut]` or `[Axidraw]`, file name, size in mm, jobs behind it, QR code |
| Cutter job released, SVG being processed | "Data processing, please wait" |
| Cutting or drawing | File name and progress |
| Frame or test square | Which one, and the job number |
| Failed | File name and reason, such as "Convert text to paths" |
| No network | "No connection" |

## 5. Hardware

### 5.1 Parts

| Part | Use | Connection to the Pi |
| --- | --- | --- |
| Raspberry Pi 2 B | Runs the label printer and both plotters | |
| Helocut HSP-1360 | Cuts vinyl | Old USB-to-serial converter, `/dev/ttyUSB0`, 9600 8N1, XON/XOFF |
| AxiDraw V3 (EiBotBoard) | Draws with a pen | USB, `/dev/ttyACM0` |
| Brother QL-820NWB | Prints labels | USB |
| 1.54" e-paper display (200 × 200 px) | Shared by all devices | SPI |
| Edimax Wi-Fi adapter | Network | USB |

The Pi powers the label printer, the converter, the AxiDraw and the Wi-Fi adapter over USB. It has reported undervoltage (`vcgencmd get_throttled` = `0x50000`), and the converter has dropped out once (section 8).

### 5.2 E-paper wiring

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

### 5.3 Axes and orientation

**Helocut (measured 2026-12-11):** HPGL **X is the roll** (any length), HPGL **Y is the knife** (at most 1200 mm, Y+ to the left). This matches the plotter's sticker. The drawing's **width runs along the roll** and its **height along the knife**. The code uses the names *roll* and *knife*. The mirror settings `PLOTTER_FLIP_KNIFE = True` and `PLOTTER_FLIP_ROLL = False` are an estimate (section 8).

**AxiDraw:** a plot comes out turned 90 degrees counterclockwise, so `plot_svg.py` rotates every drawing 90 degrees clockwise first (`ROTATE_CW_DEG`). The size limit applies to the drawing as it looks on screen.

## 6. Software

### 6.1 Platform and modules

| Part | Configuration |
| --- | --- |
| Operating system | Raspberry Pi OS Lite |
| Service | `easylabel`, the EasyLabelPrinting service; starts with the Pi and restarts after a crash |
| Job folder | Mounted with `cifs-utils` at `/mnt/plotter`; account in `/etc/plotter-nas.cred` (mode 600) |
| Cutter | `python3-svgelements` (SVG to HPGL), `python3-serial` |
| AxiDraw | Virtual environment `~/axidraw-venv` with `pyaxidraw`, `svgelements`, `hershey-fonts`; scripts in `~/axidraw/`; system package `libxslt1.1` |
| Web app | <https://jonahpi.github.io/EasyLabelPrinting/> |
| Broker | `broker.hivemq.com`, port 8883 (Pi) and 8884 WebSocket (app) |

| Path in the repository | Content |
| --- | --- |
| `pi/plotter/` | Plotter module (see 4.1) and its unit tests; `probe.py` is a manual test tool |
| `pi/main.py`, `config.py`, `mqtt_client.py` | EasyLabelPrinting files with the plotters wired in |
| `axidraw/` | `plot_svg.py`, `handwriting.py`, fonts and tests |
| `docs/` | Web app: `app.js`, `style.css`, `sw.js` |
| `wiki/` | German wiki texts and screenshots |

### 6.2 Cutter settings (`pi/config.py`)

| Setting | Value |
| --- | --- |
| Resolution | 40 plotter units per mm |
| Scale along knife and roll | 1.0 each (`PLOTTER_KNIFE_SCALE`, `PLOTTER_ROLL_SCALE`), to be calibrated |
| Maximum height | 1200 mm |
| Overlap on closed shapes | 1 mm |
| Blade offset | 0 (compensation not implemented) |
| Test square and gap | 15 mm and 5 mm (`PLOTTER_TEST_SQUARE_MM`, `PLOTTER_TEST_GAP_MM`) |
| Park position after a cut | 10 mm beyond the cut (`PLOTTER_EXIT_MM`) |
| Drop folder | `Drop here Helocut` (`PLOTTER_DROP_FOLDER`) |

### 6.3 AxiDraw settings (`pi/config.py`, `axidraw/plot_svg.py`)

| Setting | Value |
| --- | --- |
| Enabled | `AXIDRAW_ENABLED = True`; `False` runs the cutter alone |
| Drop folder | `Drop here Axidraw` (`AXIDRAW_DROP_FOLDER`) |
| Script folder and Python | `/home/pi/axidraw`, `/home/pi/axidraw-venv/bin/python` |
| Model | AxiDraw V3 (`pyaxidraw` model 1) |
| Drawing area | 300 mm × 200 mm (`MAX_WIDTH_MM`, `MAX_HEIGHT_MM`) |
| Page margin | 5 mm, because `pyaxidraw` drops edges on the page border |

### 6.4 Frame and test square

| Topic | Behaviour |
| --- | --- |
| Size of the frame | File job: the drawing's bounding box. Text job: the field of the format |
| Safety | Only with the current key, never while a job runs. **Anhalten** or deleting the file from **Waiting** stops the movement. The key's 5 minutes start again |
| AxiDraw frame | `plot_svg.py --frame`: pen stays up, outline 0.1 mm inside the field; helper file in a temp folder |
| Helocut frame | `svg_to_hpgl.frame()`: `PU` moves only |
| Test squares | In a row along the knife, 20 mm apart. No negative coordinate is ever sent |
| 20 mm shift | Always applied to cut and frame, so both agree. The starting point stays as it is |
| Row of squares | Belongs to the plotter, not the job. Restarts when a cut starts and is lost when the service restarts |
| "Sent" | The data has reached the converter; the plotter may still be cutting or waiting to go online |

### 6.5 Labels and text on the AxiDraw

| Topic | Behaviour |
| --- | --- |
| Formats | Postkarte 148 × 105 mm, Halbe Postkarte 148 × 52 mm, Adressetikett 74 × 52 mm (`FORMATS` in `handwriting.py`) |
| Fonts | **Handschrift** (default): Hershey `cursive` (`hershey-fonts`, MIT). **Normschrift**: NormStroke, ISO 3098 B (CC0, `axidraw/fonts/`). Both copied from EasyLabelPrivate; keep the two `handwriting.py` copies in step |
| Characters | Latin letters, digits, punctuation. Umlauts and accents are composed. ß becomes `ss`. € and other missing characters are rejected by name. The hyphen is halved (`HYPHEN_SCALE`) |
| Size | `var`: the largest that fits, about 8 to 2.5 mm capitals. Or 3, 4, 5 or 6 mm, rejected if the text doesn't fit. At most 12 lines and 600 characters |
| Limits | 1 to 20 copies, 20 waiting text jobs, dropped after 6 hours (`AXIDRAW_TEXT_*`) |

Processing: `textjobs.py` checks the request. `handwriting.py` turns the text (on stdin) into an SVG with `data-pen-frame="WxH"`; exit code 2 means a rejection with a message for the user. `plot_svg.py` then treats the SVG's origin as the pen position. `JobQueue.submit_text` queues one job per copy (`NNNN_Axidraw_text~2of5.svg`).

## 7. Tests

### 7.1 Unit tests

From the `pi` folder (`python3` on the Pi):

```bash
python -m unittest plotter.test_svg_to_hpgl plotter.test_jobqueue plotter.test_screens plotter.test_controller plotter.test_group plotter.test_axidraw_out plotter.test_textjobs plotter.test_headmoves
node --check ../docs/app.js
```

AxiDraw scripts, in the `axidraw` folder on a Pi with the venv: `~/axidraw-venv/bin/python -m unittest test_handwriting test_plot_svg`.

Unit tests never prove machine behaviour. Anything about the cutter's HPGL is tried on scrap vinyl.

### 7.2 Manual hardware tests

Stop the service first (`sudo systemctl stop easylabel`) and start it again afterwards.

- Cutter connection, 100 mm square at the starting point:

  ```bash
  stty -F /dev/ttyUSB0 9600 cs8 -parenb -cstopb raw ixon -crtscts
  echo -n "IN;SP1;PU0,0;PD4000,0,4000,4000,0,4000,0,0;PU0,0;" > /dev/ttyUSB0
  ```

- AxiDraw, only with paper and pen loaded and the user's go-ahead: `~/axidraw-venv/bin/python -I ~/axidraw/plot_svg.py file.svg` (`--preview` only simulates).

### 7.3 Acceptance tests

**General**

| Test | Expected result |
| --- | --- |
| SVG containing text | Moves to **Failed** with a reason the user understands |
| Empty or white text object (Hershey Text, AxiDraw) | Accepted and drawn |
| Second file during a job | Waits for its own release; the first job continues |
| Cutter and AxiDraw job waiting | The oldest is shown with one QR code, the other follows |
| Release while the other plotter runs | `busy`, the key stays valid |
| `Axidraw_logo.svg` in `Drop here Helocut` | Stays in the cutter's queue |
| Phone on mobile data | **Start** and **Cancel** work |
| Old QR code, or message without the current key | Nothing moves |
| Label printed during a cut | Label prints, the cut continues |
| Pi restarted during a job | File moves to **Failed**, nothing resumes |
| App home page | "QR-Code scannen & Auftrag freigeben" opens the camera; after a release, buttons for the next scan and the home page |
| New user with a Windows PC | Gets a job done using only the workflow steps |

**Vinyl cutter**

| Test | Expected result |
| --- | --- |
| 100 mm square | 100 mm ± 0.5 mm on both sides |
| Letter "R" as a path | Correct way round, sharp corners, closed |
| Higher than 1200 mm | **Failed**, the plotter doesn't move |
| Released with the plotter offline | Waits, then cut completely once online |
| File deleted from **Cutting** | Stops after the data it already holds |
| Test square, then **Start** | Square at the starting point; job 20 mm further along the roll, not touching it |
| Two test squares | Second beside the first along the knife |
| Change pressure on the panel after a test square | Starting point unchanged |
| **Rahmen**, twice, then **Start** | Blade stays up; the outline is where the job is then cut |
| **Anhalten** during a test square with the plotter offline | Page says stopped, job still waiting |
| After a cut | Head 10 mm beyond the cut; the cut can be removed with the roll installed |

**Pen plotter**

| Test | Expected result |
| --- | --- |
| 50 × 30 mm rectangle and a triangle | Right size, as on screen, pen lifts between shapes |
| Two jobs one after the other | Both drawn, no restart needed |
| Larger than 300 × 200 mm | **Failed**, the plotter doesn't move |
| File deleted from **Cutting** | Pen lifts, motors released |
| After a plot | Motors released |
| **Rahmen** on a file and a text job | Pen stays up, returns to the start, **Start** still works |

**Text and labels**

| Test | Expected result |
| --- | --- |
| Address with ä ö ü é, Adressetikett | Upright, 5 mm inside the field, dots visible |
| Every label form switched to Stiftplotter | Queued, wording as on the printed label |
| 3 copies | "Text 1/3" to "Text 3/3", each with its own release |
| Character that cannot be drawn (€) | Rejected, character named, nothing queued |
| Font size 4 mm | Capitals about 4 mm; too much text is rejected |
| After last copy, cancel, failure or restart | No file with the text remains |
| Log and display | Only "Text 2/5" |
| Copy not started within 6 hours | Dropped |

## 8. Open items

### 8.1 Pending (2026-12-17)

- [x] Pi: deployed on 2026-12-17 (75 g is app only; "Data processing, please wait" on the display; pen plotter jobs keep their own app page when the cutter did not start). 93 tests passed on the Pi.
- [ ] **Publish the app** with the 75 g recommendation (`docs/app.js`, cache `easylabel-v16`; A.5).
- [ ] Deploy the fix for text left behind after conversion (F4; `svg_to_hpgl.py`, 95 tests pass on the PC). The file `0069_Helocut_drawing.svg` converts to 121 × 39 mm with it.
- [ ] Commit and push the code changes (`pi/plotter/`, `docs/`).
- [ ] The cutter's USB converter dropped out again on 2026-12-17 and needed to be replugged; a software reset of the USB port did not help. Fix the power supply (8.3).

### 8.2 To check on the machines

- [ ] **Rahmen:** the user reported that it should cover only the area that will be cut, not the test square. In the code it traces exactly the cut rectangle; only the pen-up travel from the origin and back crosses the square. Confirm with the user.
- [ ] **Rahmen** never lowers the blade; squares and job don't overlap and aren't hidden by the housing.
- [ ] Cut an "R" to confirm the directions (`PLOTTER_FLIP_KNIFE`, `PLOTTER_FLIP_ROLL`).
- [ ] Calibrate the roll axis: it cut about 2 to 2.5 % too long, the knife axis is exact (`PLOTTER_ROLL_SCALE`).
- [ ] Send a long drawing with the plotter offline; check that no data is lost.
- [ ] Find the plotter button that aborts a cut at once.
- [ ] Does the plotter correct for the blade offset itself? If not, decide whether the Pi should.
- [ ] Stop an AxiDraw plot by deleting the file: pen lifts, motors released.
- [ ] Try text jobs through the app, with font sizes and Normschrift. Check that `hershey-fonts` is installed in the fablab venv and that `~/axidraw/` matches the repository.
- [ ] Run the acceptance tests (7.3).

### 8.3 Other

- [ ] Replace the Pi's power supply (5 V, 2.5 A, or a powered USB hub).
- [ ] Put the wiki texts online (state of the online pages unknown).
- [ ] Make a full SD card image (only a file backup exists, on `Y:\Fablab_LabelPrinter`).
- [ ] Find out which drawing programs users have (pixel-only sizes can come out at the wrong scale).
- [ ] Watch whether long cuts blocking the AxiDraw are a problem.
- [ ] Optional: start at the head position without setting the origin (A.2).
- [ ] Possible later: envelope format.

## Appendix A: Handover

### A.1 Where things are

| What | Where |
| --- | --- |
| This project | `C:\Users\bernd\Documents\0-Github\PrintserverPlotter`, <https://github.com/JonahPi/PrintserverPlotter> |
| Published web app | `C:\Users\bernd\Documents\0-Github\EasyLabelPrinting`, folder `docs/`, <https://github.com/JonahPi/EasyLabelPrinting> |
| Fablab Pi | `pi@10.0.0.81` (Wi-Fi; `10.0.0.119` on LAN), hostname `EasyLabel`, SSH key set up on the PC. If the address changed, look for port 22 in `10.0.0.x` |
| Code on the Pi | `~/EasyLabelPrinting/pi/`, `~/axidraw/`, `~/axidraw-venv/`. Files are copied there, not pulled |
| Unchanged EasyLabelPrinting files | On the Pi and in `pi-snapshot/` (`printer.py`, `epaper_display.py`, `key_manager.py`, `qr_generator.py`) |
| Home test Pi | `pi@192.168.11.200` with an AxiDraw (not always reachable) |
| Cutter manual | <https://www.manualslib.de/manual/138513/Helo-Hsp-360.html> (panel on page 14) |

### A.2 What has been learned about the Helocut

Do not retry these without new information.

| Tried | Result |
| --- | --- |
| Speed and pressure from the Pi: `VS`, `FS` (HPGL), `V`, `BP` (DM/PL) | No effect. Set on the panel in online mode (S+/S-, P+/P-) |
| Relative moves with `IN;SP1;PR;...` | Read as absolute positions: a square came out as an open triangle |
| Negative coordinates | The head moved wildly. Never send them |
| Trailing `SP0` | The next job moved only the knife until a restart. Never send it |
| Origin | Only settable on the panel. If not set anew after a cut, the roll probably runs back to the old origin first (assumption) |

Untried: `python3 -m plotter.probe --pr 1` and `--pr 2` (other ways to send relative moves, blade up) and `--where` (whether the plotter reports its position).

### A.3 Working rules

- Ask the user before deploying to the Pi, publishing the app, or plotting on a machine.
- The user installs downloaded packages on the Pi themselves (the permission check blocks it).
- Deploy the Pi before publishing the app when the app needs a new Pi function.

### A.4 Deploy to the Pi

Check that `/mnt/plotter/Cutting` is empty, because a restart fails a running job.

```bash
# in PrintserverPlotter/pi
ssh pi@10.0.0.81 'tar czf ~/backup-pi-$(date +%Y%m%d-%H%M%S).tgz --exclude=__pycache__ -C ~/EasyLabelPrinting pi'
tar cf - --exclude=__pycache__ plotter config.py main.py | ssh pi@10.0.0.81 'tar xf - -C ~/EasyLabelPrinting/pi'
# on the Pi, in ~/EasyLabelPrinting/pi: run the unit tests (7.1), then
sudo systemctl restart easylabel
journalctl -u easylabel -n 30
```

Changes in `axidraw/` are copied to `~/axidraw/`. Setting up a Pi from scratch is described in `README.md`.

### A.5 Publish the app

`docs/` here is the source. Compare it with the published copy, raise the cache version in `docs/sw.js`, copy the changed files to `EasyLabelPrinting/docs/`, commit and push. GitHub Pages is live after a few minutes. On the phone, close the app completely and reopen it.
