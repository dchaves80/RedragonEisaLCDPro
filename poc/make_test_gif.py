#!/usr/bin/env python3
"""Generate poc/test.gif: 240x135, 12 frames, colour bars and scrolling text.

Meant to check colours, orientation and frame order at a glance:
top bars, left to right, are red, green, blue and white.
"""
from PIL import Image, ImageDraw, ImageFont

W, H, N = 240, 135, 12
try:
    big = ImageFont.truetype("DejaVuSans-Bold.ttf", 26)
    small = ImageFont.truetype("DejaVuSans-Bold.ttf", 14)
except OSError:
    big = small = ImageFont.load_default()

frames = []
for k in range(N):
    im = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, colour in enumerate([(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)]):
        d.rectangle([i * 60, 0, i * 60 + 59, 24], fill=colour)
    x = -60 + k * (W + 60) // N
    d.text((x, 45), "LINUX", font=big, fill=(0, 255, 255))
    d.text((6, H - 22), f"frame {k + 1}/{N}", font=small, fill=(255, 200, 0))
    d.rectangle([0, 0, W - 1, H - 1], outline=(255, 0, 255))
    frames.append(im)
frames[0].save("poc/test.gif", save_all=True, append_images=frames[1:], duration=120, loop=0)
print("poc/test.gif ready")
