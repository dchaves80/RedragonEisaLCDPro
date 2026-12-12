#!/usr/bin/env python3
"""POC: subir un GIF a la pantalla del Redragon K708-RGB-PRO desde Linux.

Protocolo: docs/PROTOCOLO-PANTALLA.md (sacado del programa oficial de Windows).

Uso:
  python3 poc/gif.py info                      # solo lee: tamaño de pantalla, máximo de cuadros, perfil
  python3 poc/gif.py simular animacion.gif     # arma los paquetes y los muestra, no toca el teclado
  python3 poc/gif.py subir animacion.gif       # lo sube de verdad (solo por cable)
  python3 poc/gif.py restaurar                 # como el reset del programa oficial

Opciones de subir/simular: --intervalo MS (si no, el promedio del GIF), --max N.
"""
import argparse
import datetime
import glob
import os
import select
import sys
import time

from PIL import Image, ImageSequence

VID, PID_CABLE, PID_24G = 0x320F, 0x511B, 0x511C
REPORT_ID = 0x04
DATOS_POR_PAQUETE = 56
CMD_COMENZAR, CMD_TERMINAR, CMD_INFO = 0x01, 0x02, 0x03
CMD_LEER_CFG, CMD_ESCRIBIR_CFG = 0x05, 0x06
CMD_PREPARAR, CMD_DATOS = 0x23, 0x21
CFG_LARGO = 0x31
MODO_IMAGEN, MODO_ANIMACION = 1, 2
INTERVALO_MIN = 60


# --------------------------------------------------------------------------- paquetes

def paquete(cmd, datos=b"", largo=None, direccion=0):
    """64 bytes: 04, suma(3..63) u16 LE, cmd, largo, dirección (bytes 5..7, LE), datos desde el 8."""
    p = bytearray(64)
    p[0] = REPORT_ID
    p[3] = cmd
    p[4] = len(datos) if largo is None else largo
    p[5], p[6], p[7] = direccion & 0xFF, (direccion >> 8) & 0xFF, (direccion >> 16) & 0xFF
    p[8:8 + len(datos)] = datos
    s = sum(p[3:]) & 0xFFFF
    p[1], p[2] = s & 0xFF, s >> 8
    return bytes(p)


def hexa(b):
    return " ".join(f"{x:02x}" for x in b)


# --------------------------------------------------------------------------- teclado

def buscar_teclado():
    """Nodo hidraw de la interfaz 1 (canal de configuración) del K708 por cable."""
    hay_receptor = False
    for nodo in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        uevent = open(os.path.join(nodo, "device/uevent")).read().upper()
        intf = os.path.basename(os.path.realpath(os.path.join(nodo, "device/..")))
        hay_receptor |= f"0003:0000{VID:04X}:0000{PID_24G:04X}" in uevent
        if f"0003:0000{VID:04X}:0000{PID_CABLE:04X}" in uevent and intf.endswith(".1"):
            return "/dev/" + os.path.basename(nodo)
    if hay_receptor:
        sys.exit("El teclado está solo por el receptor 2.4G: la pantalla se carga únicamente por cable.")
    sys.exit("No encuentro el K708 (320f:511b) enchufado por cable.")


class Teclado:
    def __init__(self, ruta):
        try:
            self.fd = os.open(ruta, os.O_RDWR)
        except PermissionError:
            sys.exit(f"Sin permiso para {ruta}: instalá udev/70-redragon-k708.rules (ver README).")
        self.ruta = ruta

    def vaciar(self):
        while select.select([self.fd], [], [], 0)[0]:
            os.read(self.fd, 64)

    def transaccion(self, pkt, espera=5.0):
        """Manda un paquete y espera la respuesta que repite el comando."""
        self.vaciar()
        if pkt[3] == CMD_TERMINAR:
            time.sleep(0.010)                       # el programa oficial espera 10 ms antes de 0x02
        os.write(self.fd, pkt)
        limite = time.monotonic() + espera
        while True:
            resto = limite - time.monotonic()
            if resto <= 0 or not select.select([self.fd], [], [], resto)[0]:
                raise TimeoutError(f"sin respuesta al comando {pkt[3]:02x}")
            r = os.read(self.fd, 64)
            if len(r) < 8 or r[0] != REPORT_ID or r[3] != pkt[3]:
                continue                            # teclas u otra cosa: no es nuestra respuesta (el oficial mira solo el byte 3)
            if r[7] in (0xFF, 0xFE):
                raise RuntimeError(f"el teclado rechazó el comando {pkt[3]:02x} (estado {r[7]:02x})")
            return r

    def leer(self, cmd, largo, direccion=0):
        out = bytearray()
        for d in range(0, largo, DATOS_POR_PAQUETE):
            n = min(DATOS_POR_PAQUETE, largo - d)
            out += self.transaccion(paquete(cmd, largo=n, direccion=direccion + d))[8:8 + n]
        return bytes(out)

    def info(self):
        self.transaccion(paquete(CMD_COMENZAR))
        try:
            info = self.leer(CMD_INFO, 0x25)
            perfil = self.leer(CMD_LEER_CFG, 1, 0)[0]
            cfg = self.leer(CMD_LEER_CFG, CFG_LARGO, perfil * 0x40)
        finally:
            self.transaccion(paquete(CMD_TERMINAR))
        return info, perfil, cfg


# --------------------------------------------------------------------------- imagen

def tam_cuadro(w, h):
    t = w * h * 2
    return -(-t // 0x8000) * 0x8000                 # redondeado a 32 KiB, como el programa oficial


def leer_gif(ruta, w, h, rotar):
    img = Image.open(ruta)
    cuadros, demoras = [], []
    for f in ImageSequence.Iterator(img):
        demoras.append(f.info.get("duration", 100) or 100)
        f = f.convert("RGB")
        if rotar:
            f = f.transpose(Image.Transpose.ROTATE_90)
        if f.size != (w, h):
            f = f.resize((w, h), Image.Resampling.LANCZOS)   # el oficial estira con vecino más cercano
        cuadros.append(f)
    return cuadros, round(sum(demoras) / len(demoras))


def rgb565(cuadro, w, h):
    buf = bytearray(tam_cuadro(w, h))
    rgb = cuadro.tobytes()                          # R G B por píxel, fila por fila
    for i in range(0, len(rgb), 3):
        v = (rgb[i] >> 3) << 11 | (rgb[i + 1] >> 2) << 5 | (rgb[i + 2] >> 3)
        j = i // 3 * 2
        buf[j], buf[j + 1] = v >> 8, v & 0xFF       # byte alto primero
    return bytes(buf)


# --------------------------------------------------------------------------- subida

def bcd(n):
    return (n // 10) << 4 | (n % 10)


def armar_cfg(base, n_cuadros, intervalo, modo=MODO_ANIMACION):
    c = bytearray(base[:CFG_LARGO].ljust(CFG_LARGO, b"\0"))
    c[0x00] = 0                                     # perfil 0, como el programa oficial
    c[0x21] = modo
    c[0x22] = n_cuadros
    t = datetime.datetime.now()
    c[0x23:0x2A] = bytes([bcd(t.second), bcd(t.minute), bcd(t.hour), bcd(t.isoweekday() % 7),
                          bcd(t.day), bcd(t.month), bcd(t.year % 100)])
    c[0x2B], c[0x2C] = intervalo & 0xFF, intervalo >> 8
    c[0x2F] = 1
    return bytes(c)


def paquetes_subida(cfg, datos):
    """Orden del programa oficial: 01, [01, 06 cfg, 02], 23, 21×N, 02."""
    yield "comenzar", paquete(CMD_COMENZAR), 0
    yield "comenzar", paquete(CMD_COMENZAR), 0
    yield "config", paquete(CMD_ESCRIBIR_CFG, cfg, direccion=0), 0
    yield "terminar", paquete(CMD_TERMINAR), 0
    yield "preparar", paquete(CMD_PREPARAR), 0
    for d in range(0, len(datos), DATOS_POR_PAQUETE):
        yield "datos", paquete(CMD_DATOS, datos[d:d + DATOS_POR_PAQUETE], direccion=d), 0.5 if d == 0 else 0
    yield "terminar", paquete(CMD_TERMINAR), 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("accion", choices=["info", "simular", "subir", "restaurar"])
    ap.add_argument("gif", nargs="?")
    ap.add_argument("--intervalo", type=int, help="ms entre cuadros (por defecto, el promedio del GIF)")
    ap.add_argument("--max", type=int, default=80, help="máximo de cuadros a subir")
    a = ap.parse_args()

    w, h, rotar, maximo, base = 240, 135, False, a.max, b""
    tec = None
    if a.accion in ("info", "subir", "restaurar"):
        tec = Teclado(buscar_teclado())
        info, perfil, base = tec.info()
        w, h, rotar = info[0x1F], info[0x20], info[0x24] != 0
        maximo = min(maximo, info[0x23]) if info[0x23] else maximo
        print(f"{tec.ruta}: pantalla {w}x{h}, máximo {info[0x23]} cuadros, rotación {info[0x24]}, perfil activo {perfil}")
        print(f"  info : {hexa(info)}")
        print(f"  cfg  : {hexa(base)}")
        if a.accion == "info":
            return
        if perfil != 0:
            sys.exit("El perfil activo no es el 0. El programa oficial escribe la pantalla en el perfil 0 "
                     "y eso cambiaría las luces: pasá al perfil 0 y probá de nuevo.")
        if not (w and h):
            sys.exit("El teclado no informó el tamaño de la pantalla; no subo nada.")

    if a.accion == "restaurar":
        # como el botón reset del oficial (fcn.0046f0a0): un cuadro negro, modo imagen, 0 cuadros
        intervalo = base[0x2B] | base[0x2C] << 8 or 100
        datos = bytes(tam_cuadro(w, h))
        pasos = list(paquetes_subida(armar_cfg(base, 0, intervalo, MODO_IMAGEN), datos))
        n_cuadros = 0
        print(f"restaurar: un cuadro negro, modo imagen, 0 cuadros, {len(pasos)} paquetes")
    else:
        if not a.gif:
            sys.exit("Falta el GIF.")
        cuadros, demora = leer_gif(a.gif, w, h, rotar)
        if len(cuadros) > maximo:
            print(f"El GIF tiene {len(cuadros)} cuadros; subo los primeros {maximo}.")
            cuadros = cuadros[:maximo]
        n_cuadros = len(cuadros)
        intervalo = max(INTERVALO_MIN, min(a.intervalo or demora, 0xFFFF))
        datos = b"".join(rgb565(c, w, h) for c in cuadros)
        pasos = list(paquetes_subida(armar_cfg(base, n_cuadros, intervalo), datos))
        print(f"{n_cuadros} cuadros de {w}x{h}, {intervalo} ms entre cuadros, {len(datos)} bytes, {len(pasos)} paquetes")

    if a.accion == "simular":
        for i, (nombre, pkt, _) in enumerate(pasos):
            if nombre != "datos" or i < 8 or i == len(pasos) - 2:
                print(f"{nombre:9s} {hexa(pkt)}")
            elif i == 8:
                print("…")
        return

    espera = 50.0 if n_cuadros > 50 else 5.0
    inicio = time.monotonic()
    for i, (nombre, pkt, pausa) in enumerate(pasos, 1):
        t0 = time.monotonic()
        try:
            # 0x23 borra la memoria de la pantalla: tarda según la cantidad de cuadros (36 → más de 5 s)
            tec.transaccion(pkt, 60.0 if nombre == "preparar" else espera)
        except Exception as e:
            print(f"\nfalló en el paquete {i}/{len(pasos)} ({nombre}): {e}")
            if nombre == "datos":
                tec.transaccion(paquete(CMD_TERMINAR))
            sys.exit(1)
        if nombre == "preparar":
            print(f"preparar (0x23): {time.monotonic() - t0:.1f} s")
        if pausa:
            time.sleep(pausa)
        if i % 200 == 0 or i == len(pasos):
            print(f"\r{i}/{len(pasos)} paquetes ({time.monotonic() - inicio:.0f} s)", end="", flush=True)
    print("\nlisto: mirá la pantalla del teclado")


if __name__ == "__main__":
    main()
