#!/usr/bin/env python3
"""Genera poc/prueba.gif: 240x135, 12 cuadros, barras de color + texto que se desplaza.
Sirve para ver de un vistazo si los colores, la orientación y el orden de cuadros están bien."""
from PIL import Image, ImageDraw, ImageFont

W, H, N = 240, 135, 12
try:
    fuente = ImageFont.truetype("DejaVuSans-Bold.ttf", 26)
    chica = ImageFont.truetype("DejaVuSans-Bold.ttf", 14)
except OSError:
    fuente = chica = ImageFont.load_default()
cuadros = []
for k in range(N):
    im = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, c in enumerate([(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)]):
        d.rectangle([i * 60, 0, i * 60 + 59, 24], fill=c)          # arriba: R G B blanco, de izq. a der.
    x = -60 + k * (W + 60) // N
    d.text((x, 45), "LINUX", font=fuente, fill=(0, 255, 255))
    d.text((6, H - 22), f"cuadro {k + 1}/{N}", font=chica, fill=(255, 200, 0))
    d.rectangle([0, 0, W - 1, H - 1], outline=(255, 0, 255))
    cuadros.append(im)
cuadros[0].save("poc/prueba.gif", save_all=True, append_images=cuadros[1:], duration=120, loop=0)
print("poc/prueba.gif listo")
