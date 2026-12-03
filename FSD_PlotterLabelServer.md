# FSD: Plotter and Label Server

**Date:** 2026-12-04
**Status:** Planned. The plotter connection has not been tested yet.

[TOC]

## 1. Summary

Fablab users cut vinyl by copying an SVG file into a network folder from a fablab computer or laptop. A Raspberry Pi checks the file and shows a QR code on its e-paper display. Scanning the code with a phone and tapping **Start** releases the cut to the Helocut HSP-1360.

The plotter becomes a second device in the existing EasyLabelPrinting system. Both devices share one Raspberry Pi 2 B, the display, the web app (PWA) and the MQTT broker.

### Decisions

| Topic | Decision | Reason |
| --- | --- | --- |
| Raspberry Pi | Label printer's Pi 2 B | It stands next to the plotter and has free USB ports |
| Inkcut | Not used | It needs someone to operate it on screen |
| Placing a job | Network folder | Fablab computers can reach the Pi, and users install nothing |
| Releasing a job | QR code and phone | Proves that someone is standing at the plotter |
| Phone connection | Public MQTT broker | The phone can be on any network, including mobile data |

## 2. User workflow

Nothing is cut until someone at the plotter scans the code on the display.

1. Open `\\plotter\cut` on a fablab computer and copy the SVG into **Drop here**.
2. Load the vinyl and set the starting point on the plotter.
3. Check the job on the display, scan the QR code with a phone and tap **Start**.
4. Set the plotter to online if it isn't already. Cutting starts.
5. To stop, press stop on the plotter and delete the file from **Cutting**.

The folder a file is in shows its status:

```mermaid
flowchart LR
    drop["Drop here"] --> check{"Can it be cut?"}
    check -- yes --> waiting["Waiting<br/>until QR release"]
    check -- no --> failed["Failed<br/>with a reason file"]
    waiting -- Start --> cutting["Cutting<br/>starts when online"]
    waiting -- cancelled --> failed
    cutting --> done["Done"]
    cutting -- stopped --> failed
```

## 3. Display and QR release

The display shows the next job or the latest error. Waiting labels come first because they print in seconds.

| State | Display shows |
| --- | --- |
| Ready | "Ready" and the folder address |
| Job waiting | Job number, file name, size in mm, number of jobs behind it, QR code |
| Released, plotter offline | "Set plotter to online" |
| Cutting | File name and progress |
| Failed | File name and reason, such as "Convert text to paths" |
| No network | "No connection" |

The QR code opens the EasyLabelPrinting PWA, extended by a plotter page with **Start** and **Cancel** buttons.

Anyone can read and send messages on a public broker, so each release is protected:

- Each QR code contains a random key. It works once and expires after 5 minutes.
- The Pi ignores messages without the current key.
- Opening the link never starts the blade. The user has to tap **Start**.
- File names and drawings never go through the broker. The app shows only the job number.
- The app confirms the action only after the Pi has replied.

## 4. Hardware

| Part | Use | Connection to the Pi |
| --- | --- | --- |
| Raspberry Pi 2 B | Runs the label printer and the plotter | |
| Helocut HSP-1360 | Cuts vinyl | Old USB-to-serial converter, free USB port |
| Brother QL-820NWB | Prints labels | USB |
| 1.54" e-paper display (200 × 200 px) | Shared by both devices | SPI |
| Edimax Wi-Fi adapter | Network | USB |

If the old converter doesn't work with Linux, replace it with a current one.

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
| F3 | Content | Cut the path of every visible shape. Ignore colour and line thickness. |
| F4 | Content | Reject files that contain text, images or clipping masks. The reason file tells the user to convert text to paths. |
| F5 | Width | Reject drawings wider than the maximum cutting width. |
| F6 | Position | Start the drawing at the point set on the plotter, without empty margins. |
| F7 | Quality | Cut inner shapes before outer ones. Correct for the blade offset and overlap the ends of closed shapes. |
| F8 | Queue | Queue further files in order of arrival. Each one needs its own release. |
| F9 | Release | Cut only after someone scans the job's QR code and taps **Start**. |
| F10 | Security | Accept **Start** and **Cancel** only with the waiting job's current key. |
| F11 | Plotter offline | Hold a released file and start it as soon as the plotter is online. |
| F12 | Stop | Stop sending data when the file is deleted from **Cutting**, then lift the blade. |
| F13 | Restart | After a power cut, move any released file to **Failed**. Never resume a cut. |
| F14 | No connection | If the internet or the broker is down, keep jobs waiting and show it on the display. A running cut continues. |
| F15 | Display | Show the next job, progress and errors on the e-paper display. |
| F16 | Label printer | Label printing keeps working during a cut. |
| F17 | Clean-up | Delete files from **Done** and **Failed** after 7 days. |

## 6. Software configuration

The plotter is a new module in the EasyLabelPrinting program, on the same Pi.

| Part | Configuration |
| --- | --- |
| Operating system | Raspberry Pi OS Lite, as already installed |
| Shared folder | Samba share `cut`, reachable only from the fablab network |
| Folder access | One shared account, `fablab`, with a password. Windows 11 can block shares without one. |
| Network name | `plotter`, with a fixed address reserved in the router |
| SVG conversion | `python3-svgelements`, output as HPGL |
| Plotter connection | `python3-serial`, on the USB converter |
| Service | `easylabel`, the existing service, starts with the Pi and restarts after a crash |
| PWA | <https://jonahpi.github.io/EasyLabelPrinting/>, extended by a plotter page |
| MQTT broker | `broker.hivemq.com`, encrypted. Port 8883 for the Pi, port 8884 (WebSocket) for the PWA. |

### MQTT topics

| Topic | Direction | Purpose | Status |
| --- | --- | --- | --- |
| `easylabel/data` | PWA to Pi | Label content | Exists |
| `easylabel/release` | PWA to Pi | Label release with key | Exists |
| `easylabel/status` | Pi to PWA | Label printer online or offline | Exists |
| `easyplot/release` | PWA to Pi | Job number, key, and start or cancel | New |
| `easyplot/status` | Pi to PWA | Job number and its state | New |

### Plotter settings (`pi/config.py`)

| Setting | Starting value |
| --- | --- |
| Resolution | 40 plotter units per mm |
| Blade offset | 0.25 mm |
| Overlap on closed shapes | 1 mm |
| Maximum cutting width | Measure on the plotter |
| Port | `/dev/ttyUSB0`, to be confirmed |
| Baud rate and handshake | Read from the plotter |

## 7. Open actions

### 7.1 Fablab: test the plotter connection

Do this first, because everything else depends on it.

- [ ] Note the baud rate, data bits, parity, handshake and command language (HPGL or DM/PL) from the plotter's menu.
- [ ] Plug the converter into the Pi and check that Linux recognises it:

  ```bash
  lsusb
  ls /dev/ttyUSB*
  ```

- [ ] Load scrap vinyl or a pen, set the starting point and keep hands clear. Send a 100 mm square, replacing `9600` with the plotter's baud rate:

  ```bash
  stty -F /dev/ttyUSB0 9600 cs8 -parenb -cstopb raw ixon -crtscts
  echo -n "IN;SP1;PU0,0;PD4000,0,4000,4000,0,4000,0,0;PU0,0;" > /dev/ttyUSB0
  ```

- [ ] Set the plotter to offline, send the square again, then go back online. The whole square should be cut.
- [ ] Repeat the offline test with a long drawing once the SVG conversion works. If data is lost, users must set the plotter to online before they tap **Start**.

### 7.2 Fablab: other questions

- [ ] Does the plotter correct for the blade offset itself? If so, the Pi must not do it too.
- [ ] Can it report when a cut is finished? If not, the Pi estimates the time.
- [ ] What is the maximum cutting width?
- [ ] Which drawing programs do users have? Some save only pixel sizes, which can come out at the wrong scale.

### 7.3 Development

- [ ] Clone the EasyLabelPrinting code from <https://github.com/JonahPi/EasyLabelPrinting>.
- [ ] Back up the Pi's SD card.
- [ ] Build the SVG conversion and check its output without cutting.
- [ ] Add the shared folder and the job queue.
- [ ] Add the plotter screens to the display.
- [ ] Add the plotter page to the PWA and the `easyplot/` topics.
- [ ] Run the acceptance tests with a pen or scrap vinyl.

## 8. Acceptance tests

| Test | Expected result |
| --- | --- |
| 100 mm square | Measures 100 mm ± 0.5 mm on both sides |
| Letter "R" converted to a path | Correct way round, sharp corners, closed outline |
| SVG containing text | Moves to **Failed** with a reason the user understands |
| Drawing that is too wide | Moves to **Failed**, and the plotter doesn't move |
| Second file during a cut | Waits for its own release, and the first cut continues |
| File deleted from **Cutting** | Plotter stops after the data it already holds |
| Job released with the plotter offline | Waits, then is cut completely once the plotter is online |
| Pi restarted during a cut | File moves to **Failed**, and cutting doesn't resume |
| Phone on mobile data | **Start** and **Cancel** both work |
| Photo of an old QR code scanned | Nothing is cut |
| Start message without the current key | Nothing is cut |
| Label printed during a cut | Label prints, and the cut continues without a pause |
| New user with a Windows PC | Cuts a file using only the workflow steps |
