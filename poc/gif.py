#!/usr/bin/env python3
"""Proof of concept: upload a GIF to the Redragon K708-RGB-PRO screen from Linux.

Protocol: docs/SCREEN-PROTOCOL.md (recovered from the official Windows software).

Usage:
  python3 poc/gif.py info                   # read-only: screen size, max frames, active profile
  python3 poc/gif.py dry-run animation.gif  # build and print the packets, never touches the keyboard
  python3 poc/gif.py upload animation.gif   # upload for real (wired connection only)
  python3 poc/gif.py restore                # same as the official software's reset button

Options for upload/dry-run: --interval MS (default: the GIF's average frame delay), --max N.
"""
import argparse
import datetime
import glob
import os
import select
import sys
import time

from PIL import Image, ImageSequence

VID, PID_WIRED, PID_RECEIVER = 0x320F, 0x511B, 0x511C
REPORT_ID = 0x04
DATA_PER_PACKET = 56
CMD_BEGIN, CMD_END, CMD_INFO = 0x01, 0x02, 0x03
CMD_READ_CFG, CMD_WRITE_CFG = 0x05, 0x06
CMD_SCREEN_ERASE, CMD_SCREEN_DATA = 0x23, 0x21
CFG_LEN = 0x31
MODE_IMAGE, MODE_ANIMATION = 1, 2
MIN_INTERVAL = 60


# --------------------------------------------------------------------------- packets

def packet(cmd, data=b"", length=None, address=0):
    """64 bytes: 04, sum(3..63) u16 LE, cmd, length, address (bytes 5..7, LE), data from byte 8."""
    p = bytearray(64)
    p[0] = REPORT_ID
    p[3] = cmd
    p[4] = len(data) if length is None else length
    p[5], p[6], p[7] = address & 0xFF, (address >> 8) & 0xFF, (address >> 16) & 0xFF
    p[8:8 + len(data)] = data
    s = sum(p[3:]) & 0xFFFF
    p[1], p[2] = s & 0xFF, s >> 8
    return bytes(p)


def hexdump(b):
    return " ".join(f"{x:02x}" for x in b)


# --------------------------------------------------------------------------- keyboard

def find_keyboard():
    """hidraw node of interface 1 (the configuration channel) of the wired K708."""
    receiver = False
    for node in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        uevent = open(os.path.join(node, "device/uevent")).read().upper()
        intf = os.path.basename(os.path.realpath(os.path.join(node, "device/..")))
        receiver |= f"0003:0000{VID:04X}:0000{PID_RECEIVER:04X}" in uevent
        if f"0003:0000{VID:04X}:0000{PID_WIRED:04X}" in uevent and intf.endswith(".1"):
            return "/dev/" + os.path.basename(node)
    if receiver:
        sys.exit("The keyboard is only connected through the 2.4G receiver: the screen can only be loaded over USB cable.")
    sys.exit("K708 (320f:511b) not found on a USB cable connection.")


class Keyboard:
    def __init__(self, path):
        try:
            self.fd = os.open(path, os.O_RDWR)
        except PermissionError:
            sys.exit(f"No permission on {path}: install udev/70-redragon-k708.rules (see README).")
        self.path = path

    def drain(self):
        while select.select([self.fd], [], [], 0)[0]:
            os.read(self.fd, 64)

    def transact(self, pkt, timeout=5.0):
        """Send one packet and wait for the reply that echoes the command byte."""
        self.drain()
        if pkt[3] == CMD_END:
            time.sleep(0.010)                       # the official software waits 10 ms before 0x02
        os.write(self.fd, pkt)
        deadline = time.monotonic() + timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([self.fd], [], [], left)[0]:
                raise TimeoutError(f"no reply to command {pkt[3]:02x}")
            r = os.read(self.fd, 64)
            if len(r) < 8 or r[0] != REPORT_ID or r[3] != pkt[3]:
                continue                            # key events or other traffic (the official software only checks byte 3)
            if r[7] in (0xFF, 0xFE):
                raise RuntimeError(f"keyboard rejected command {pkt[3]:02x} (status {r[7]:02x})")
            return r

    def read(self, cmd, length, address=0):
        out = bytearray()
        for d in range(0, length, DATA_PER_PACKET):
            n = min(DATA_PER_PACKET, length - d)
            out += self.transact(packet(cmd, length=n, address=address + d))[8:8 + n]
        return bytes(out)

    def info(self):
        self.transact(packet(CMD_BEGIN))
        try:
            info = self.read(CMD_INFO, 0x25)
            profile = self.read(CMD_READ_CFG, 1, 0)[0]
            cfg = self.read(CMD_READ_CFG, CFG_LEN, profile * 0x40)
        finally:
            self.transact(packet(CMD_END))
        return info, profile, cfg


# --------------------------------------------------------------------------- image

def frame_size(w, h):
    t = w * h * 2
    return -(-t // 0x8000) * 0x8000                 # rounded up to 32 KiB, like the official software


def load_gif(path, w, h, rotate):
    img = Image.open(path)
    frames, delays = [], []
    for f in ImageSequence.Iterator(img):
        delays.append(f.info.get("duration", 100) or 100)
        f = f.convert("RGB")
        if rotate:
            f = f.transpose(Image.Transpose.ROTATE_90)
        if f.size != (w, h):
            f = f.resize((w, h), Image.Resampling.LANCZOS)   # the official software uses nearest neighbour
        frames.append(f)
    return frames, round(sum(delays) / len(delays))


def rgb565(frame, w, h):
    buf = bytearray(frame_size(w, h))
    rgb = frame.tobytes()                           # R G B per pixel, row by row
    for i in range(0, len(rgb), 3):
        v = (rgb[i] >> 3) << 11 | (rgb[i + 1] >> 2) << 5 | (rgb[i + 2] >> 3)
        j = i // 3 * 2
        buf[j], buf[j + 1] = v >> 8, v & 0xFF       # high byte first
    return bytes(buf)


# --------------------------------------------------------------------------- upload

def bcd(n):
    return (n // 10) << 4 | (n % 10)


def build_cfg(base, frame_count, interval, mode=MODE_ANIMATION):
    c = bytearray(base[:CFG_LEN].ljust(CFG_LEN, b"\0"))
    c[0x00] = 0                                     # profile 0, like the official software
    c[0x21] = mode
    c[0x22] = frame_count
    t = datetime.datetime.now()
    c[0x23:0x2A] = bytes([bcd(t.second), bcd(t.minute), bcd(t.hour), bcd(t.isoweekday() % 7),
                          bcd(t.day), bcd(t.month), bcd(t.year % 100)])
    c[0x2B], c[0x2C] = interval & 0xFF, interval >> 8
    c[0x2F] = 1
    return bytes(c)


def upload_packets(cfg, data):
    """Same order as the official software: 01, [01, 06 cfg, 02], 23, 21×N, 02."""
    yield "begin", packet(CMD_BEGIN), 0
    yield "begin", packet(CMD_BEGIN), 0
    yield "config", packet(CMD_WRITE_CFG, cfg, address=0), 0
    yield "end", packet(CMD_END), 0
    yield "erase", packet(CMD_SCREEN_ERASE), 0
    for d in range(0, len(data), DATA_PER_PACKET):
        yield "data", packet(CMD_SCREEN_DATA, data[d:d + DATA_PER_PACKET], address=d), 0.5 if d == 0 else 0
    yield "end", packet(CMD_END), 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["info", "dry-run", "upload", "restore"])
    ap.add_argument("gif", nargs="?")
    ap.add_argument("--interval", type=int, help="ms between frames (default: the GIF's average delay)")
    ap.add_argument("--max", type=int, default=80, help="maximum number of frames to upload")
    a = ap.parse_args()

    w, h, rotate, max_frames, base = 240, 135, False, a.max, b""
    kb = None
    if a.action in ("info", "upload", "restore"):
        kb = Keyboard(find_keyboard())
        info, profile, base = kb.info()
        w, h, rotate = info[0x1F], info[0x20], info[0x24] != 0
        max_frames = min(max_frames, info[0x23]) if info[0x23] else max_frames
        print(f"{kb.path}: screen {w}x{h}, max {info[0x23]} frames, rotation {info[0x24]}, active profile {profile}")
        print(f"  info : {hexdump(info)}")
        print(f"  cfg  : {hexdump(base)}")
        if a.action == "info":
            return
        if profile != 0:
            sys.exit("The active profile is not 0. The official software writes the screen settings to profile 0, "
                     "which would change the lighting: switch to profile 0 and try again.")
        if not (w and h):
            sys.exit("The keyboard did not report its screen size; nothing uploaded.")

    if a.action == "restore":
        # like the official reset button (fcn.0046f0a0): one black frame, image mode, frame count 0
        interval = base[0x2B] | base[0x2C] << 8 or 100
        data = bytes(frame_size(w, h))
        steps = list(upload_packets(build_cfg(base, 0, interval, MODE_IMAGE), data))
        frame_count = 0
        print(f"restore: one black frame, image mode, frame count 0, {len(steps)} packets")
    else:
        if not a.gif:
            sys.exit("Missing GIF file.")
        frames, delay = load_gif(a.gif, w, h, rotate)
        if len(frames) > max_frames:
            print(f"The GIF has {len(frames)} frames; uploading the first {max_frames}.")
            frames = frames[:max_frames]
        frame_count = len(frames)
        interval = max(MIN_INTERVAL, min(a.interval or delay, 0xFFFF))
        data = b"".join(rgb565(f, w, h) for f in frames)
        steps = list(upload_packets(build_cfg(base, frame_count, interval), data))
        print(f"{frame_count} frames of {w}x{h}, {interval} ms per frame, {len(data)} bytes, {len(steps)} packets")

    if a.action == "dry-run":
        for i, (name, pkt, _) in enumerate(steps):
            if name != "data" or i < 8 or i == len(steps) - 2:
                print(f"{name:7s} {hexdump(pkt)}")
            elif i == 8:
                print("…")
        return

    timeout = 50.0 if frame_count > 50 else 5.0
    start = time.monotonic()
    for i, (name, pkt, pause) in enumerate(steps, 1):
        t0 = time.monotonic()
        try:
            # 0x23 erases the screen memory: it takes longer with more frames (36 frames → over 5 s)
            kb.transact(pkt, 60.0 if name == "erase" else timeout)
        except Exception as e:
            print(f"\nfailed at packet {i}/{len(steps)} ({name}): {e}")
            if name == "data":
                kb.transact(packet(CMD_END))
            sys.exit(1)
        if name == "erase":
            print(f"erase (0x23): {time.monotonic() - t0:.1f} s")
        if pause:
            time.sleep(pause)
        if i % 200 == 0 or i == len(steps):
            print(f"\r{i}/{len(steps)} packets ({time.monotonic() - start:.0f} s)", end="", flush=True)
    print("\ndone: check the keyboard screen")


if __name__ == "__main__":
    main()
