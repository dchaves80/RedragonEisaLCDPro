#!/usr/bin/env python3
"""Generate poc/nodlan.gif: a NODLAN ASCII animation for the 240x135 screen.

- dim red character rain in the background;
- the NODLAN logo drawn with characters, "decoding" itself in the first frames;
- a cyan sweep across the logo, glitch frames with row shifts and colour split;
- a self-typing status line with a blinking cursor, chamfered corners.

Also writes poc/nodlan-preview.png with every frame on a grid, for review.
"""
import glob
import random

from PIL import Image, ImageChops, ImageDraw, ImageFont

W, H = 240, 135
FRAMES = 36
DELAY = 90                                    # ms per frame
BLACK = (5, 0, 3)
RED = (255, 0, 64)
RED_DARK = (90, 0, 24)
RED_MID = (160, 0, 40)
CYAN = (0, 240, 255)
WHITE = (255, 230, 240)

FONT_CANDIDATES = ["/usr/share/fonts/TTF/JetBrainsMonoNerdFont-Bold.ttf",
                   "/usr/share/fonts/*/JetBrainsMono*Bold.ttf",
                   "/usr/share/fonts/**/DejaVuSansMono-Bold.ttf"]
CW, CH = 5, 8                                 # character cell size
COLS, ROWS = W // CW, 12                      # logo and rain use the top 12 rows
GLYPHS = "#@%&$0101<>/\\|=+*NODLAN"
LOGO_GLYPHS = "#@%&$8B0"


def find_font():
    for pattern in FONT_CANDIDATES:
        hits = glob.glob(pattern, recursive=True)
        if hits:
            return hits[0]
    raise SystemExit("No bold monospace font found (install JetBrains Mono or DejaVu Sans Mono).")


FONT = find_font()
random.seed(708)
small = ImageFont.truetype(FONT, 8)
status_font = ImageFont.truetype(FONT, 9)


def logo_mask():
    """Low-resolution mask of the NODLAN logo: one value per character cell."""
    m = Image.new("L", (COLS * 10, ROWS * 10), 0)
    d = ImageDraw.Draw(m)
    size = 40
    while True:                               # largest font size that fits with a margin
        big = ImageFont.truetype(FONT, size + 4)
        box = d.textbbox((0, 0), "NODLAN", font=big)
        if box[2] - box[0] > m.width * 0.92 or box[3] - box[1] > m.height * 0.86:
            break
        size += 4
    big = ImageFont.truetype(FONT, size)
    box = d.textbbox((0, 0), "NODLAN", font=big)
    tw, th = box[2] - box[0], box[3] - box[1]
    d.text(((m.width - tw) // 2 - box[0], (m.height - th) // 2 - box[1]), "NODLAN", font=big, fill=255)
    m = m.resize((COLS, ROWS), Image.Resampling.BOX)
    return [[m.getpixel((c, r)) > 90 for c in range(COLS)] for r in range(ROWS)]


LOGO = logo_mask()
LOGO_COLS = [c for c in range(COLS) if any(LOGO[r][c] for r in range(ROWS))]
X0, X1 = min(LOGO_COLS), max(LOGO_COLS)
LOGO_ROWS = [r for r in range(ROWS) if any(LOGO[r])]
Y0, Y1 = min(LOGO_ROWS), max(LOGO_ROWS)


def in_logo_box(r, c):
    return Y0 - 1 <= r <= Y1 + 1 and X0 - 1 <= c <= X1 + 1


# rain: one drop per column, each with its own speed, phase and length
DROPS = [(random.uniform(0.25, 0.7), random.uniform(0, ROWS + 8), random.randint(3, 7)) for _ in range(COLS)]
CHARS = [[random.choice(GLYPHS) for _ in range(COLS)] for _ in range(ROWS)]
LOGO_CHARS = [[random.choice(LOGO_GLYPHS) for _ in range(COLS)] for _ in range(ROWS)]
STATUS = ">_ NODLAN // GRID ONLINE"
GLITCH_FRAMES = {9, 10, 22, 30}


def frame(k):
    im = Image.new("RGB", (W, H), BLACK)
    d = ImageDraw.Draw(im)
    decoded = min(1.0, k / 8)                 # 0 → 1 over the first 8 frames
    sweep = X0 - 4 + (k * (X1 - X0 + 10)) // FRAMES

    for r in range(ROWS):
        for c in range(COLS):
            x, y = c * CW, 4 + r * CH
            if LOGO[r][c]:
                if random.random() > decoded:   # still "decoding"
                    d.text((x, y), random.choice(GLYPHS), font=small, fill=CYAN)
                    continue
                if random.random() < 0.08:
                    LOGO_CHARS[r][c] = random.choice(LOGO_GLYPHS)
                dist = abs(c - sweep)
                colour = WHITE if dist == 0 else CYAN if dist <= 2 else RED
                d.text((x, y), LOGO_CHARS[r][c], font=small, fill=colour)
            elif not in_logo_box(r, c):
                speed, phase, length = DROPS[c]
                head = (phase + k * speed * 2) % (ROWS + 8)
                behind = head - r
                if 0 <= behind < length:
                    if random.random() < 0.15:
                        CHARS[r][c] = random.choice(GLYPHS)
                    colour = RED_MID if behind < 1 else RED_DARK
                    d.text((x, y), CHARS[r][c], font=small, fill=colour)

    # status line typed out over time, with a blinking cursor
    n = min(len(STATUS), max(0, (k - 6) * 2))
    text = STATUS[:n]
    yb = H - 30
    d.text((10, yb), text, font=status_font, fill=CYAN)
    if k % 4 < 2:
        cx = 10 + d.textlength(text, font=status_font) + 1
        d.rectangle([cx, yb + 1, cx + 4, yb + 10], fill=CYAN)
    # progress bar and percentage
    filled = int((W - 20) * min(1, k / (FRAMES - 6)))
    d.rectangle([10, H - 14, W - 10, H - 11], outline=RED_DARK)
    d.rectangle([10, H - 14, 10 + filled, H - 11], fill=RED)
    d.text((W - 62, yb), f"[{k * 3 % 100:02d}%]" if k < FRAMES - 6 else "[OK]", font=status_font,
           fill=RED if k < FRAMES - 6 else CYAN)

    # chamfered corners
    L, b = 14, 3
    for (x, y, sx, sy) in [(1, 1, 1, 1), (W - 2, 1, -1, 1), (1, H - 2, 1, -1), (W - 2, H - 2, -1, -1)]:
        d.line([(x, y + sy * L), (x, y + sy * b), (x + sx * b, y), (x + sx * L, y)], fill=RED, width=1)

    if k in GLITCH_FRAMES:
        im = glitch(im)
    return im


def glitch(im):
    r, g, b = im.split()
    r = ImageChops.offset(r, 2, 0)
    b = ImageChops.offset(b, -2, 0)
    im = Image.merge("RGB", (r, g, b))
    for _ in range(4):
        y = random.randint(0, H - 8)
        height = random.randint(2, 7)
        strip = im.crop((0, y, W, y + height))
        im.paste(ImageChops.offset(strip, random.choice([-14, -8, 8, 14]), 0), (0, y))
    return im


def main():
    frames = [frame(k) for k in range(FRAMES)]
    frames[0].save("poc/nodlan.gif", save_all=True, append_images=frames[1:], duration=DELAY, loop=0)
    cols = 6
    rows = -(-FRAMES // cols)
    sheet = Image.new("RGB", (cols * (W + 4), rows * (H + 4)), (40, 40, 40))
    for i, f in enumerate(frames):
        sheet.paste(f, ((i % cols) * (W + 4), (i // cols) * (H + 4)))
    sheet.save("poc/nodlan-preview.png")
    print(f"poc/nodlan.gif: {FRAMES} frames of {W}x{H} at {DELAY} ms")


if __name__ == "__main__":
    main()
