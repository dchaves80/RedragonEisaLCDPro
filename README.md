# k708-lcd

Cambiar la imagen de la pantalla del teclado **Redragon K708-RGB-PRO** (USB `320f:511b`) desde Linux, sin el programa de Windows.

Estado: **prueba de concepto**. El protocolo salió del análisis estático del programa oficial ([docs/PROTOCOLO-PANTALLA.md](docs/PROTOCOLO-PANTALLA.md)), y la parte base del protocolo la documentó [AbdoMoh96/redragon-keyboard](https://github.com/AbdoMoh96/redragon-keyboard).

## Requisitos

- Teclado enchufado **por cable** (por el receptor 2.4G la pantalla no se puede cargar).
- Python 3 con Pillow.
- Permiso sobre el `hidraw` del teclado:

```sh
sudo cp udev/70-redragon-k708.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=hidraw --action=change
```

## Uso

```sh
python3 poc/gif.py info                    # solo lee: tamaño de pantalla, máximo de cuadros, perfil activo
python3 poc/gif.py simular mi.gif          # muestra los paquetes sin tocar el teclado
python3 poc/gif.py subir mi.gif            # sube el GIF
python3 poc/gif.py subir mi.gif --intervalo 80
```

- El GIF se estira a la pantalla (240×135) sin respetar la proporción.
- Todos los cuadros se muestran con el mismo intervalo: por defecto, el promedio de las demoras del GIF (mínimo 60 ms).
- Igual que el programa oficial, la subida escribe la configuración del **perfil 0**. Si el perfil activo es otro, el script no sube nada.

`poc/hacer_gif_prueba.py` genera `poc/prueba.gif`, pensado para revisar colores, orientación y orden de cuadros: arriba, de izquierda a derecha, barras roja, verde, azul y blanca.
