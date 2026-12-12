#!/usr/bin/env python3
"""Genera poc/nodlan.gif: animación NODLAN en ASCII para la pantalla de 240x135.

- lluvia de caracteres en rojo apagado de fondo;
- el logo NODLAN armado con caracteres, que se "decodifica" al principio;
- un barrido cyan que recorre el logo, glitches con corrimiento de filas y separación de color;
- línea de estado que se escribe sola con cursor que parpadea, esquinas biseladas.

También guarda poc/nodlan-vista.png con todos los cuadros en una grilla, para revisarla.
"""
import random

from PIL import Image, ImageChops, ImageDraw, ImageFont

W, H = 240, 135
N = 36
DEMORA = 90                                   # ms por cuadro
NEGRO = (5, 0, 3)
ROJO = (255, 0, 64)
ROJO_OSC = (90, 0, 24)
ROJO_MED = (160, 0, 40)
CYAN = (0, 240, 255)
BLANCO = (255, 230, 240)

FUENTE = "/usr/share/fonts/TTF/JetBrainsMonoNerdFont-Bold.ttf"
CW, CH = 5, 8                                 # celda de cada caracter
COLS, FILAS = W // CW, 12                     # el logo y la lluvia usan las 12 filas de arriba
GLIFOS = "#@%&$0101<>/\\|=+*NODLAN"
LOGO_GLIFOS = "#@%&$8B0"

random.seed(708)
chica = ImageFont.truetype(FUENTE, 8)
estado_f = ImageFont.truetype(FUENTE, 9)


def mascara_logo():
    """Máscara del logo NODLAN en baja resolución: un valor por celda."""
    m = Image.new("L", (COLS * 10, FILAS * 10), 0)
    d = ImageDraw.Draw(m)
    tam = 40
    while True:                               # la fuente más grande que entre con margen
        grande = ImageFont.truetype(FUENTE, tam + 4)
        caja = d.textbbox((0, 0), "NODLAN", font=grande)
        if caja[2] - caja[0] > m.width * 0.92 or caja[3] - caja[1] > m.height * 0.86:
            break
        tam += 4
    grande = ImageFont.truetype(FUENTE, tam)
    caja = d.textbbox((0, 0), "NODLAN", font=grande)
    tw, th = caja[2] - caja[0], caja[3] - caja[1]
    d.text(((m.width - tw) // 2 - caja[0], (m.height - th) // 2 - caja[1]), "NODLAN", font=grande, fill=255)
    m = m.resize((COLS, FILAS), Image.Resampling.BOX)
    return [[m.getpixel((c, f)) > 90 for c in range(COLS)] for f in range(FILAS)]


LOGO = mascara_logo()
LOGO_COLS = [c for c in range(COLS) if any(LOGO[f][c] for f in range(FILAS))]
X0, X1 = min(LOGO_COLS), max(LOGO_COLS)
LOGO_FILAS = [f for f in range(FILAS) if any(LOGO[f])]
Y0, Y1 = min(LOGO_FILAS), max(LOGO_FILAS)


def en_caja(f, c):
    return Y0 - 1 <= f <= Y1 + 1 and X0 - 1 <= c <= X1 + 1

# lluvia: una gota por columna, con velocidad y fase propias
GOTAS = [(random.uniform(0.25, 0.7), random.uniform(0, FILAS + 8), random.randint(3, 7)) for _ in range(COLS)]
CHARS = [[random.choice(GLIFOS) for _ in range(COLS)] for _ in range(FILAS)]
LOGO_CH = [[random.choice(LOGO_GLIFOS) for _ in range(COLS)] for _ in range(FILAS)]
ESTADO = ">_ NODLAN // GRID ONLINE"
GLITCH = {9, 10, 22, 30}


def cuadro(k):
    im = Image.new("RGB", (W, H), NEGRO)
    d = ImageDraw.Draw(im)
    decod = min(1.0, k / 8)                   # 0 → 1 en los primeros 8 cuadros
    barrido = X0 - 4 + (k * (X1 - X0 + 10)) // N

    for f in range(FILAS):
        for c in range(COLS):
            x, y = c * CW, 4 + f * CH
            if LOGO[f][c]:
                if random.random() > decod:   # todavía "decodificando"
                    d.text((x, y), random.choice(GLIFOS), font=chica, fill=CYAN)
                    continue
                if random.random() < 0.08:
                    LOGO_CH[f][c] = random.choice(LOGO_GLIFOS)
                dist = abs(c - barrido)
                col = BLANCO if dist == 0 else CYAN if dist <= 2 else ROJO
                d.text((x, y), LOGO_CH[f][c], font=chica, fill=col)
            elif not en_caja(f, c):
                vel, fase, largo = GOTAS[c]
                cabeza = (fase + k * vel * 2) % (FILAS + 8)
                atras = cabeza - f
                if 0 <= atras < largo:
                    if random.random() < 0.15:
                        CHARS[f][c] = random.choice(GLIFOS)
                    col = ROJO_MED if atras < 1 else ROJO_OSC
                    d.text((x, y), CHARS[f][c], font=chica, fill=col)

    # línea de estado escrita de a poco, con cursor que parpadea
    n = min(len(ESTADO), max(0, (k - 6) * 2))
    texto = ESTADO[:n]
    yb = H - 30
    d.text((10, yb), texto, font=estado_f, fill=CYAN)
    if k % 4 < 2:
        cx = 10 + d.textlength(texto, font=estado_f) + 1
        d.rectangle([cx, yb + 1, cx + 4, yb + 10], fill=CYAN)
    # barra de "carga" y nodo que late
    largo = int((W - 20) * min(1, k / (N - 6)))
    d.rectangle([10, H - 14, W - 10, H - 11], outline=ROJO_OSC)
    d.rectangle([10, H - 14, 10 + largo, H - 11], fill=ROJO)
    d.text((W - 62, yb), f"[{k * 3 % 100:02d}%]" if k < N - 6 else "[OK]", font=estado_f,
           fill=ROJO if k < N - 6 else CYAN)

    # esquinas biseladas
    L, b = 14, 3
    for (x, y, sx, sy) in [(1, 1, 1, 1), (W - 2, 1, -1, 1), (1, H - 2, 1, -1), (W - 2, H - 2, -1, -1)]:
        d.line([(x, y + sy * L), (x, y + sy * b), (x + sx * b, y), (x + sx * L, y)], fill=ROJO, width=1)

    if k in GLITCH:
        im = glitch(im)
    return im


def glitch(im):
    r, g, b = im.split()
    r = ImageChops.offset(r, 2, 0)
    b = ImageChops.offset(b, -2, 0)
    im = Image.merge("RGB", (r, g, b))
    for _ in range(4):
        y = random.randint(0, H - 8)
        alto = random.randint(2, 7)
        tira = im.crop((0, y, W, y + alto))
        im.paste(ImageChops.offset(tira, random.choice([-14, -8, 8, 14]), 0), (0, y))
    return im


def main():
    cuadros = [cuadro(k) for k in range(N)]
    cuadros[0].save("poc/nodlan.gif", save_all=True, append_images=cuadros[1:], duration=DEMORA, loop=0)
    cols = 6
    filas = -(-N // cols)
    hoja = Image.new("RGB", (cols * (W + 4), filas * (H + 4)), (40, 40, 40))
    for i, c in enumerate(cuadros):
        hoja.paste(c, ((i % cols) * (W + 4), (i // cols) * (H + 4)))
    hoja.save("poc/nodlan-vista.png")
    print(f"poc/nodlan.gif: {N} cuadros de {W}x{H} a {DEMORA} ms")


if __name__ == "__main__":
    main()
