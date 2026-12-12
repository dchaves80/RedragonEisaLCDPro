# Redragon K708-RGB-PRO: screen protocol

How the official Windows software uploads images and animations to the keyboard's LCD, and what was later confirmed on real hardware.

- **Source:** static analysis of `Redragon K708-RGB-PRO.exe` (32-bit PE, MFC + DuiLib + OpenCV 3.2, built 2024-07-10). The software was never executed. Its PDB path mentions a "TFT colour screen, 82-key, tri-mode" keyboard.
- **Tools:** rizin 0.8.2 with the rz-ghidra 0.8.0 decompiler. Where the decompiler failed, the disassembly was read.
- **Addresses** are virtual (image base `0x400000`). `this` is the keyboard object: vtable `0x6b73e8`, constructor `0x49c160`; the USB protocol object lives at `this+0x87c`.
- **Base protocol:** documented in [AbdoMoh96/redragon-keyboard — MECHANICS.md](https://github.com/AbdoMoh96/redragon-keyboard/blob/main/MECHANICS.md). This document adds the screen part, which is listed there as unused.

## Summary

| Item | Value |
|---|---|
| Resolution | Reported by the keyboard: `devinfo[0x1f]` = width, `devinfo[0x20]` = height. **240 × 135** (confirmed) |
| Pixel format | **RGB565 big-endian** (high byte first): `RRRRRGGG GGGBBBBB` (confirmed) |
| Pixel order | Row by row, left to right, top to bottom (`idx = row*W + col`) (confirmed) |
| Frame size | `W*H*2` rounded up to a multiple of **0x8000** (32 KiB): 64,800 → **65,536** bytes |
| Animation | Frames back to back in one stream, no per-frame header |
| Data command | **`0x21`**: 56 bytes per packet, **24-bit** address in bytes 5–7 |
| Erase command | **`0x23`**, no data |
| Mode, count, interval | In the **settings block** (cmd `0x06`): byte `0x21` = mode, `0x22` = frame count, `0x2b`–`0x2c` = interval in ms (u16 LE) |
| Limits | Frame count ≤ `devinfo[0x23]` (**90** on the tested unit). Interval ≥ 60 ms |
| Connection | **Wired only** (`320f:511b`). Over the 2.4G receiver the software refuses to upload |

## Hardware results (2026-12-12)

Tested on a K708-RGB-PRO, firmware `0x0202`, over USB cable from Linux (`hidraw`, interface 1):

- `devinfo`: `aa 55 00 00 03 80 18 00 02 00 00 00 00 00 00 00 00 00 00 00 00 0f 32 1b 51 00 01 00 03 01 06 f0 87 03 12 5a 00` → 240×135, max 90 frames, rotation 0.
- Factory settings block: mode 2, 59 frames (`0x3b`), interval 100 ms.
- A 12-frame upload (14,050 packets) took 38 s; a 36-frame upload (42,137 packets) took about 110 s. Average **~2.6 ms per packet** (full-speed USB, 1 ms polling, one request/reply per packet).
- **`0x23` duration grows with the frame count** already set in the settings block: with 36 frames it took more than 5 s (the software's default read timeout). Use a long timeout (60 s) for this command.
- Colours, orientation and frame order displayed correctly.
- **Restore** (one black frame, mode 1, count 0) leaves the screen **blank**: the factory animation is not stored separately and is lost once overwritten. After writing mode 1, the keyboard reports mode 2 when the block is read back.
- Lighting settings in the block were unchanged after uploads.

## 1. Packet (reminder)

Same as MECHANICS.md: a 64-byte output report with id `0x04`, sent with `WriteFile` (`fcn.004cc6b0`), followed by a 64-byte reply read (`fcn.004cc5f0`). Building and waiting happen in `fcn.004810b0`.

| Byte | Content |
|---|---|
| 0 | `0x04` |
| 1–2 | Sum of bytes 3..63, u16 LE |
| 3 | Command |
| 4 | Data length in this packet |
| 5–6 | Address, LE |
| 7 | For `0x21`, the **high byte of the address** (24-bit address). 0 for other commands |
| 8..63 | Data: up to 56 (`0x38`) bytes over cable, 24 (`0x18`) over 2.4G (`fcn.00484790`) |

Reply handling (`fcn.004810b0`):
- If reply byte 3 does not match the command, the software reads again, **2 attempts** in total (`0x481731`).
- Reply byte 7 = `0xFF` → error -102; `0xFE` → error -103. Either aborts the upload (`0x483830`, `0x48384e`).
- Write timeout: 1000 ms wired, 5000 ms on 2.4G (`0x4815b0`/`0x4815e0`).
- Read timeout: 5000 ms, raised to **50,000 ms** when uploading more than 50 frames (global flag `0x6f702c`, `0x48168a`).

## 2. Device info (cmd `0x03`)

`fcn.00482430` reads 37 (`0x25`) bytes. Reply data starts at byte 8, so `devinfo[i] = reply[8+i]`, stored at `this+0x1534`. On connect, `fcn.0049eab0` (`0x49ebc1`..`0x49ec18`) copies:

| `devinfo[...]` | Reply byte | Goes to | Meaning |
|---|---|---|---|
| `0x05` | 13 | | Number of keys (already in MECHANICS.md) |
| `0x1f` | 39 | `this+0x2888` | **Screen width** (u8) |
| `0x20` | 40 | `this+0x288c` | **Screen height** (u8) |
| `0x22` | 42 | added to `this+0x2844` | Counter shown in the "too many frames" error. Exact use unknown |
| `0x23` | 43 | compared with the frame count | **Maximum frames** accepted (`0x4afc59`) |
| `0x24` | 44 | `this+0x2890` | **Rotation**: if non-zero, imported images are rotated 90° counter-clockwise before scaling (`fcn.004b1380`) |

## 3. Frame buffer

Built in `fcn.004af900` (single frame, `0x4afa4f`..`0x4afb1c`) and `fcn.004afbf0` (all frames, `0x4afdc2`..`0x4afe8f`). Both do:

```c
frame_size = W*H*2;
if (frame_size % 0x8000) frame_size = (frame_size/0x8000 + 1) * 0x8000;   // pad to 32 KiB
buf = malloc(frame_size * n_frames);                                       // padding left uninitialised
for (k = 0; k < n_frames; k++)
  for (row = 0; row < H; row++)
    for (col = 0; col < W; col++) {
      px = &frame[k].pix[row*0x780 + col*8];          // struct {u8 R,G,B,_; i32 Flag}
      v  = (px.R>>3)<<11 | (px.G>>2)<<5 | (px.B>>3);  // RGB565
      out = buf + k*frame_size + (row*W + col)*2;
      out[0] = v >> 8;  out[1] = v & 0xFF;            // high byte first
    }
```

- R, G, B order in the pixel struct comes from the JSON writer (`fcn.004b29e0`: byte +0 → `"Red"` at `0x4b2e3a`, +1 → `"Green"`, +2 → `"Blue"`) and from the OpenCV BGR → struct copy (`fcn.004b1160`: `R = mat[2]`, `G = mat[1]`, `B = mat[0]`).
- Padding contains garbage from `malloc` (`fcn.0061b194`); zeros work fine.

### Image import (PC side only, OpenCV)

- Still image: `fcn.004b0de0` uses `cv::imread`. GIF or AVI: `fcn.004b1620` uses `cv::VideoCapture::open/read` and reads **every** frame. Per-frame GIF delays are **ignored**: one interval applies to the whole animation.
- Each frame goes through `fcn.004b1380`:
  1. If `devinfo[0x24] != 0`: `cv::transpose` + `cv::flip(…, 0)`, i.e. rotate 90° counter-clockwise.
  2. If the size is not W×H: `cv::resize(src, dst, Size(W,H), 0, 0, INTER_NEAREST)`. Stretches without keeping the aspect ratio (`push 0` at `0x4b1531`).
  3. `fcn.004b1160` copies the result into the pixel buffer.
- Editor limit: existing plus imported frames ≤ `this+0x2884` = 80 (`0x4b17e1`). Saving to JSON is capped at 25 frames (`0x4b37e1`).

## 4. Upload sequence

Triggered by the `uploading_frame_btn` and `uploading_all_frame_btn` buttons, from `fcn.0045be20` (`0x45cb8a`, `0x45cc3c`).

### 4.1 All frames: animation (`fcn.004afbf0`)

Checks first:
1. Connected over 2.4G (`this+0xec8 != 0`) → returns -1, shows *"Only the wired mode upload is supported!"*.
2. `this+0x2880 == 1` (always, see 4.3) and frame count > `devinfo[0x23]` → returns -2, *"Exceeds the maximum upload frame rate!"*.
3. More than 50 frames (`0x32`) → returns -3, *"The upload frame number is too large, please wait patiently"*, sets `0x6f702c` and **retries** with a 50 s read timeout (`0x45ce2f`).

Then sends, in order:

| # | Packet | Function | Details |
|---|---|---|---|
| 1 | `01` (begin) | `fcn.00481df0` | len 0, address 0 |
| 2 | (local) | | `cfg[0x21] = 2`, `cfg[0x22] = n_frames` (`0x4afee2`, `0x4aff0a`) |
| 3 | `01` (begin, again) | inside `fcn.004a0990` (vtable+0x294) | |
| 4 | `06` write settings | `fcn.00483e00(cfg, 0x31, 0<<6)` | len `0x31` (49), address **0**, `cfg[0] = 0`. Carries mode, count, interval and clock (section 5) |
| 5 | `02` (end) | `fcn.00482000` | `Sleep(10)` before sending |
| 6 | `23` | `fcn.004833f0` | No data (len 0, address 0). Erases the screen memory; duration grows with the frame count |
| 7 | `21` × N | `fcn.00483600(buf, frame_size*n)` | See below |
| 8 | `02` (end) | `fcn.00482000` | `Sleep(10)` before sending |

`0x21` packets (`fcn.00483600`, `0x483600`..`0x483894`):
- `byte4 = min(56, total - address)`, `bytes5..7 = address` (24-bit LE), `byte8.. = buf[address : address+len]`.
- The address advances by 56 and is **global**: it starts at 0 and does not reset per frame. Frame *k* starts at `k * frame_size` (`k * 0x10000` for 240×135).
- **After the first packet** (address 0) there is a `Sleep(500)` (`0x483889`).
- If a reply fails, or its byte 7 is `FF`/`FE`, the loop stops. The final `02` is still sent; the software ignores the error.
- One 65,536-byte frame takes 1,171 packets; the last one carries 16 bytes.

### 4.2 Single frame: still image (`fcn.004af900`)

Same as above, except:
- No maximum-frames check. The wired-only check is still done.
- The buffer is the selected frame only (`this+0x2864`): one `frame_size`.
- `cfg[0x21] = this+0x2880`, which is **1**.
- `cfg[0x22] = 1`, or `0` when called from "restore defaults" (global flag `0x6f70a4`, section 7).

### 4.3 Screen mode

- `this+0x2880` is set by `fcn.004b5140` from the `screen_mode_combo_Select` combo, which **does not exist in the skin**, so it keeps the constructor value **1** (`0x49c437`); `this+0x2884` stays at 80.
- The skin has a hidden `Screen_mode_select` combo with "desktop / custom / hardware info" options. Nothing reads it.
- In practice the software only sends `cfg[0x21] = 1` (image) and `2` (animation). There is no separate "clock" mode command. Other values are untested.

## 5. Settings block (cmd `0x05`/`0x06`, 49 bytes)

Built by `fcn.004a0990` (vtable+0x294). Matches MECHANICS.md, plus the screen fields:

| Byte | Field | Source |
|---|---|---|
| `0x00` | Active profile. Screen paths always write **0** | argument 2 |
| `0x01`..`0x19` | Lighting, polling rate, etc. | see MECHANICS.md |
| **`0x21`** | **Screen mode**: 1 = image, 2 = animation | `this+0x2378` |
| **`0x22`** | **Frame count** (0 on restore) | `this+0x2379` |
| `0x23`..`0x29` | Clock in BCD: sec, min, hour, weekday (0 = Sunday), day, month, year % 100 | `localtime` |
| **`0x2b`–`0x2c`** | **Frame interval in ms**, u16 LE | `this+0x2840` |
| `0x2d` | Key debounce (KeyShake) | |
| `0x2e` | Added to the `0x2844` counter on read. Unknown | |
| `0x2f` | Constant `1` | |

- The software starts from its in-memory copy (`this+0x2357`, read with `fcn.0049ec50`) and overwrites only the changed fields.
- **Note:** both screen paths, and changing the interval (`0x45fe93`), call vtable+0x294 with `(0, 0, 1, …)`: they always write to **address 0 with byte 0 = 0**, i.e. profile 0, even when another profile is active.
- Interval: read from `frame_interval_time_edit` by `fcn.004b4990` (integer, **minimum 60**, 100 if the control is missing). Editing it immediately sends `01`/`06`/`02` without re-uploading frames (`fcn.004b4b20`, `0x45fe69`..`0x45fead`). Also saved as `FrameIntervalTime` in JSON (`fcn.00451c70`).

## 6. Limits

- Frames: `≤ devinfo[0x23]` (90 on the tested unit). The editor allows 80, the JSON file 25. Above 50 the software warns and extends the read timeout.
- With a 24-bit address and 64 KiB per frame, up to 256 frames would be addressable; the keyboard sets the real limit.
- Interval: 60 to 65,535 ms (u16). No maximum in the software.
- Connection: wired only (`0x511b`). Over 2.4G (`0x511c`) the software refuses before sending anything (`this+0xec8`, set in `fcn.00466920` at `0x466db6`, together with `fcn.00484790(2)`).

## 7. Restore / reset

- There is no screen-specific reset command.
- The `device_reset_btn` button (`fcn.0046f0a0`):
  1. Calls vtable+0x28c → `0x49f6b0` → vtable+0x288 = `fcn.0049f700`, which rewrites the default key table and settings.
  2. Sets `0x6f70a4 = 1`.
  3. Reloads `ScreenFrame.json` (`fcn.004b2310`); the bundled default is **one all-black frame**.
  4. If the screen tab is selected, uploads that frame with `fcn.004af900`, **`cfg[0x21]=1`, `cfg[0x22]=0`** (`0x46f3ec`).
- On hardware this leaves the screen blank (see "Hardware results").
- Other previously undocumented commands:
  - `0xAA` (`fcn.00484500`): link check. Only sent over 2.4G (`+0x64c`); OK if `reply[8] == 0xFF`.
  - `0x0B` (`fcn.004838b0`, called from `fcn.004ad400` ← `fcn.004a3580`, lighting mode 0x13 "Custom"): writes the Custom mode per-key colours to keyboard memory.
  - `0x17` (`fcn.00482c60`, from `fcn.004bb6b0`): uploads `ShootData_*.Shoot` and `macro.config` data, 56 bytes at a time.
  - `0x1A` (`fcn.00484310`): reads N bytes at an address (`0x493e90`, `0x49f1d0`).
  - `0x1C` (`fcn.00482220`, from `fcn.004ca3d0` ← `fcn.00463100`): no data, purpose unknown, not screen-related.

## 8. Open questions

- What `cfg[0x21] = 0` or other values do (clock? hardware info?).
- Whether writing the settings to the active profile, instead of profile 0, also works.
- Whether uploads can be pipelined (several packets in flight) to go faster than ~2.6 ms per packet.
- Meaning of `devinfo[0x22]` and `cfg[0x2e]`.
