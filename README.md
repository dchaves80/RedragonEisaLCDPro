# RedragonEisaLCDPro

Linux control for the **Redragon K708-RGB-PRO** keyboard with LCD screen (USB `320f:511b`): upload your own GIFs and images to the screen without Redragon's Windows-only software.

> **Status: proof of concept.** Screen uploads work on real hardware. A full console configurator (lighting, key remapping, macros, screen, clock) is in progress.

## Supported hardware

| Model | USB ID | Screen | Notes |
|---|---|---|---|
| Redragon K708-RGB-PRO (wired) | `320f:511b` | 240×135, up to 90 frames | Tested |
| Redragon K708-RGB-PRO (2.4G receiver) | `320f:511c` | — | Screen uploads are wired-only, as in the official software |

Other K708 variants (K708AK, K708GG, K708MC, K708GF, K708WLG) share the same board and will likely work. The keyboard reports its own screen size and frame limit, so nothing is hard-coded.

## Requirements

- Keyboard connected with the **USB cable**.
- Python 3 and [Pillow](https://pypi.org/project/pillow/).
- Access to the keyboard's `hidraw` device without root:

```sh
sudo cp udev/70-redragon-k708.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=hidraw --action=change
```

## Usage

```sh
python3 poc/gif.py info                      # read-only: screen size, frame limit, active profile
python3 poc/gif.py dry-run my.gif            # print the packets, never touches the keyboard
python3 poc/gif.py upload my.gif             # upload to the screen
python3 poc/gif.py upload my.gif --interval 80
python3 poc/gif.py restore                   # same as the official software's reset (blank screen)
```

- Frames are stretched to the screen size (240×135) without keeping the aspect ratio.
- All frames share one interval: by default the average delay of the GIF (minimum 60 ms).
- Uploads take time: about 3 seconds per frame (36 frames ≈ 110 s), because the keyboard accepts 56 bytes per packet and acknowledges each one. The official software is just as slow.
- Like the official software, an upload writes the settings of **profile 0**. If another profile is active, the script stops without uploading.
- Uploading replaces the factory animation, which cannot be read back from the keyboard. `restore` leaves the screen blank.

### Sample animations

- `poc/nodlan.py` generates `poc/nodlan.gif`, a NODLAN ASCII animation (preview: `poc/nodlan-preview.png`).
- `poc/make_test_gif.py` generates `poc/test.gif`, a test pattern to check colours, orientation and frame order: the top bars are red, green, blue and white, left to right.

![NODLAN animation preview](poc/nodlan-preview.png)

## How it works

The protocol was recovered by static analysis of the official Windows software, without running it. See [docs/SCREEN-PROTOCOL.md](docs/SCREEN-PROTOCOL.md).

In short: frames are converted to RGB565 (big-endian), padded to 32 KiB each, and streamed with command `0x21` in 56-byte packets after an erase command (`0x23`). Frame count, mode and interval travel in the 49-byte settings block (command `0x06`).

## Credits

- The base packet format and the lighting/keys/macros commands were first documented by [AbdoMoh96/redragon-keyboard](https://github.com/AbdoMoh96/redragon-keyboard).

## License

[MIT](LICENSE). Not affiliated with Redragon.
