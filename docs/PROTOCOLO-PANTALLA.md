# Redragon K708-RGB-PRO: protocolo de la pantalla

Estudio del 2026-12-12, **solo análisis estático**. No se ejecutó el `.exe` ni ninguna DLL y no se tocó el teclado.

- Binario: `extraido/app/Redragon K708-RGB-PRO.exe` (PE de 32 bits, MFC + DuiLib + OpenCV 3.2, compilado el 2024-07-10). El PDB se llama `...-8373-丰润-7156-TFT彩屏-82KEY-三模幻彩机械键盘-英文版-V0108-20240710\NeoUsb.pdb` ("TFT 彩屏" quiere decir pantalla TFT a color).
- Herramientas: rizin 0.8.2 con el decompilador rz-ghidra 0.8.0, cargado a mano desde el scratchpad. Algunas funciones hacen fallar al decompilador y en esas se leyó el desensamblado.
- Las direcciones son virtuales (base `0x400000`). `this` es el objeto teclado, con vtable `0x6b73e8` y constructor `0x49c160`. El objeto de protocolo USB está en `this+0x87c`.
- Base: el protocolo general documentado en [MECHANICS.md de AbdoMoh96](https://github.com/AbdoMoh96/redragon-keyboard/blob/main/MECHANICS.md). Este documento agrega la parte de la pantalla, que allá figura como "no usada".

## Resumen

| Qué | Valor |
|---|---|
| Resolución | La informa el teclado: `devinfo[0x1f]` es el ancho y `devinfo[0x20]` el alto. Casi seguro son **240 × 135** |
| Formato de píxel | **RGB565 big-endian**, es decir el byte alto primero: `RRRRRGGG GGGBBBBB` |
| Orden | Fila por fila, de izquierda a derecha y de arriba abajo (`idx = fila*W + col`) |
| Tamaño por cuadro | `W*H*2` redondeado hacia arriba a un múltiplo de **0x8000** (32 KiB). Con 240×135 da 64 800 bytes, que se rellenan hasta **65 536** |
| Animación | Los cuadros van uno detrás del otro en un solo flujo, sin cabecera por cuadro |
| Comando de datos | **`0x21`**: 56 bytes por paquete y dirección de **24 bits** en los bytes 5, 6 y 7 |
| Comando previo | **`0x23`**, sin datos |
| Modo, cantidad e intervalo | Viajan en el **bloque de configuración** (cmd `0x06`): byte `0x21` = modo, `0x22` = cantidad de cuadros, `0x2b`–`0x2c` = intervalo en ms (u16 LE) |
| Límite | Cantidad de cuadros ≤ `devinfo[0x23]`. Intervalo ≥ 60 ms |
| Conexión | **Solo por cable** (`320f:511b`). Con el receptor 2.4G la app se niega a subir |

## 1. Paquete (recordatorio)

Es igual que en MECHANICS.md: un reporte de salida de 64 bytes con id `0x04`, mandado con `WriteFile` (`fcn.004cc6b0`). Después se lee una respuesta de 64 bytes (`fcn.004cc5f0`). El armado y la espera están en `fcn.004810b0`.

| Byte | Contenido |
|---|---|
| 0 | `0x04` |
| 1–2 | Suma de los bytes 3..63, u16 LE |
| 3 | Comando |
| 4 | Largo de los datos de este paquete |
| 5–6 | Dirección, LE |
| 7 | Con `0x21` es el **byte alto de la dirección** (dirección de 24 bits). En los demás comandos va 0 |
| 8..63 | Datos: hasta 56 (`0x38`) bytes por cable y 24 (`0x18`) por 2.4G (`fcn.00484790`) |

Respuesta (en `fcn.004810b0`):
- Si el byte 3 de la respuesta no coincide con el comando enviado, la app vuelve a leer. Lo intenta **2 veces** en total (`0x481731`).
- Si el byte 7 de la respuesta es `0xFF` da error -102, y si es `0xFE` da error -103. En los dos casos la subida se corta (`0x483830`, `0x48384e`).
- Tiempo de espera de escritura: 1000 ms por cable y 5000 ms por 2.4G (`0x4815b0`/`0x4815e0`).
- Tiempo de espera de lectura: 5000 ms. Sube a **50 000 ms** cuando se suben más de 50 cuadros, porque se prende la bandera global `0x6f702c` (`0x48168a`).

## 2. Info del dispositivo (cmd `0x03`) y lo que se lee de la pantalla

`fcn.00482430` lee 37 (`0x25`) bytes. Los datos de la respuesta arrancan en el byte 8, así que `devinfo[i] = resp[8+i]`, y se guardan en `this+0x1534`. Al conectar, `fcn.0049eab0` (`0x49ebc1`..`0x49ec18`) copia esto:

| `devinfo[...]` | Byte de la respuesta | Va a | Uso |
|---|---|---|---|
| `0x05` | 13 | | Cantidad de teclas N (ya estaba en MECHANICS.md) |
| `0x1f` | 39 | `this+0x2888` | **Ancho W** de la pantalla (u8) |
| `0x20` | 40 | `this+0x288c` | **Alto H** de la pantalla (u8) |
| `0x22` | 42 | se suma a `this+0x2844` | Contador que se muestra en el error de "demasiados cuadros". Uso exacto sin confirmar |
| `0x23` | 43 | se compara con la cantidad de cuadros | **Máximo de cuadros** que acepta el teclado (`0x4afc59`) |
| `0x24` | 44 | `this+0x2890` | **Rotación**: si no es 0, al importar una imagen se gira 90° antihorario antes de escalar (`fcn.004b1380`) |

Por qué casi seguro es 240×135:
- `DefaultData/ScreenFrame.json` trae 1 cuadro de **32 400** píxeles, que son 240 × 135.
- El búfer de píxeles de cada cuadro tiene un paso de fila de `0x780` bytes: 240 píxeles × 8 bytes por píxel (`0x4afa55`).
- La tira de miniaturas `screen_view_tab` mide 135 px de alto (`Skin/XML/DeviceXml/keyboarddevice.xml`).
- La resolución coincide con la de los paneles ST7789 de 1,14" (135×240).

## 3. Cómo se arma el búfer de imagen

El código está en `fcn.004af900` (un cuadro, `0x4afa4f`..`0x4afb1c`) y en `fcn.004afbf0` (todos los cuadros, `0x4afdc2`..`0x4afe8f`). Los dos hacen lo mismo:

```c
tam_cuadro = W*H*2;
if (tam_cuadro % 0x8000) tam_cuadro = (tam_cuadro/0x8000 + 1) * 0x8000;   // relleno hasta 32 KiB
buf = malloc(tam_cuadro * n_cuadros);                                       // el relleno no se pone en cero (malloc)
for (k = 0; k < n_cuadros; k++)
  for (fila = 0; fila < H; fila++)
    for (col = 0; col < W; col++) {
      px = &cuadro[k].pix[fila*0x780 + col*8];         // struct {u8 R,G,B,_; i32 Flag}
      v  = (px.R>>3)<<11 | (px.G>>2)<<5 | (px.B>>3);   // RGB565
      out = buf + k*tam_cuadro + (fila*W + col)*2;
      out[0] = v >> 8;  out[1] = v & 0xFF;             // byte alto primero
    }
```

- El orden R, G, B dentro del struct del píxel sale de dos lugares. Uno es quien guarda el JSON (`fcn.004b29e0`): el byte +0 va a `"Red"` (`0x4b2e3a`), el +1 a `"Green"` y el +2 a `"Blue"`. El otro es quien pasa la imagen de OpenCV, que viene en BGR, al struct (`fcn.004b1160`): `R = mat[2]`, `G = mat[1]`, `B = mat[0]`.
- El relleno de cada cuadro queda con basura (sale de `malloc`, `fcn.0061b194`). Con mandar ceros alcanza.

### Importación de imágenes (OpenCV, solo del lado de la PC)

- Imagen fija: `fcn.004b0de0` usa `cv::imread`. GIF o AVI: `fcn.004b1620` usa `cv::VideoCapture::open/read` y lee **todos** los cuadros. Las demoras propias del GIF **no se usan**: hay un solo intervalo para toda la animación.
- Cada cuadro pasa por `fcn.004b1380`:
  1. Si `devinfo[0x24] != 0`, hace `cv::transpose` y `cv::flip(…, 0)`, o sea gira 90° antihorario.
  2. Si el tamaño no es W×H, hace `cv::resize(src, dst, Size(W,H), 0, 0, INTER_NEAREST)`. Estira la imagen sin respetar la proporción y usa vecino más cercano (`push 0` en `0x4b1531`).
  3. `fcn.004b1160` copia el resultado al búfer de píxeles.
- Límite del editor: la cantidad de cuadros existentes más los importados tiene que ser ≤ `this+0x2884`, que vale 80 (`0x4b17e1`). Para guardar en el JSON el máximo es 25 cuadros (`0x4b37e1`).

## 4. Secuencia de subida

Se dispara con los botones `uploading_frame_btn` y `uploading_all_frame_btn`, desde `fcn.0045be20` (`0x45cb8a`, `0x45cc3c`).

### 4.1 Todos los cuadros: animación (`fcn.004afbf0`)

Primero hace estas verificaciones:
1. Si está conectado por 2.4G (`this+0xec8 != 0`), devuelve -1 y muestra *"Only the wired mode upload is supported!"*.
2. Si `this+0x2880 == 1` (siempre lo es, ver 4.3) y la cantidad de cuadros supera `devinfo[0x23]`, devuelve -2 y muestra *"Exceeds the maximum upload frame rate!"*.
3. Si hay más de 50 cuadros (`0x32`), devuelve -3, muestra *"The upload frame number is too large, please wait patiently"*, prende `0x6f702c` y **vuelve a intentar** con la espera de lectura en 50 s (`0x45ce2f`).

Después manda estos paquetes, en orden (dir = dirección):

| # | Paquete | Función | Detalle |
|---|---|---|---|
| 1 | `01` (comenzar) | `fcn.00481df0` | len 0, dir 0 |
| 2 | (local) | | `cfg[0x21] = 2` y `cfg[0x22] = n_cuadros` (`0x4afee2`, `0x4aff0a`) |
| 3 | `01` (comenzar, otra vez) | dentro de `fcn.004a0990` (vtable+0x294) | |
| 4 | `06` escribir config | `fcn.00483e00(cfg, 0x31, 0<<6)` | len `0x31` (49), dir **0**, `cfg[0] = 0`. Lleva el modo, la cantidad, el intervalo y la hora (ver sección 5) |
| 5 | `02` (terminar) | `fcn.00482000` | `Sleep(10)` antes de mandar |
| 6 | `23` | `fcn.004833f0` | Sin datos (len 0, dir 0). Probablemente "preparar o borrar la flash de la pantalla" (**suposición**) |
| 7 | `21` × N | `fcn.00483600(buf, tam_cuadro*n)` | Ver abajo |
| 8 | `02` (terminar) | `fcn.00482000` | `Sleep(10)` antes de mandar |

Paquetes `0x21` (`fcn.00483600`, `0x483600`..`0x483894`):
- `byte4 = min(56, total - dir)`, `byte5..7 = dir` (24 bits LE) y `byte8.. = buf[dir : dir+len]`.
- `dir` avanza de a 56 y es **global**: arranca en 0 y no vuelve a 0 en cada cuadro. El cuadro *k* empieza en `k * tam_cuadro`, que con 240×135 es `k * 0x10000`.
- **Después del primer paquete** (el de dirección 0) hay un `Sleep(500)` (`0x483889`). Probablemente es para que el teclado borre la flash.
- Si la respuesta falla, o su byte 7 vale `FF` o `FE`, el ciclo se corta. Igual se manda el `02` final, porque la app ignora el error.
- Para 1 cuadro de 65 536 bytes son 1171 paquetes, y el último lleva 16 bytes.

### 4.2 Un solo cuadro: imagen fija (`fcn.004af900`)

Es igual a la anterior, con estas diferencias:
- No controla el máximo de cuadros. La verificación de "solo cable" sí la hace.
- El búfer es solo el cuadro elegido (`this+0x2864`): un único `tam_cuadro`.
- `cfg[0x21] = this+0x2880`, que vale **1**.
- `cfg[0x22] = 1`, o `0` si se llama desde "restaurar valores de fábrica" (bandera global `0x6f70a4`, ver sección 7).

### 4.3 "Modo de pantalla"

- `this+0x2880` lo pone `fcn.004b5140` a partir del combo `screen_mode_combo_Select`, pero ese combo **no existe en la skin**. Por eso queda en el valor del constructor, que es **1** (`0x49c437`), y `this+0x2884` queda en 80.
- En la skin hay un combo oculto, `Screen_mode_select`, con las opciones "桌面显示 / 自定义模式 / 硬件信息" (escritorio / personalizado / info de hardware). Nadie lo lee.
- En la práctica, la app solo manda `cfg[0x21] = 1` (imagen) y `cfg[0x21] = 2` (animación). No hay comando aparte para cambiar a "reloj". Qué hacen el 0 u otros valores de `cfg[0x21]` es **desconocido**.

## 5. Bloque de configuración (cmd `0x05`/`0x06`, 49 bytes)

Lo arma `fcn.004a0990`, que es la vtable+0x294. Coincide con MECHANICS.md y agrega los campos de la pantalla:

| Byte | Campo | Origen |
|---|---|---|
| `0x00` | Perfil activo. En las rutas de pantalla siempre va **0** | argumento 2 |
| `0x01`..`0x19` | Luces, sondeo, etc. | ver MECHANICS.md |
| **`0x21`** | **Modo de pantalla**: 1 = imagen, 2 = animación | `this+0x2378` |
| **`0x22`** | **Cantidad de cuadros** (0 al restaurar) | `this+0x2379` |
| `0x23`..`0x29` | Hora en BCD: seg, min, hora, día de la semana (0 = domingo), día, mes, año%100 | `localtime` |
| **`0x2b`–`0x2c`** | **Intervalo entre cuadros en ms**, u16 LE | `this+0x2840` |
| `0x2d` | Antirrebote de teclas (KeyShake) | |
| `0x2e` | Se suma al contador de `0x2844` al leer. Desconocido | |
| `0x2f` | `1` constante | |

- Al escribir, la app parte de la copia en memoria (`this+0x2357`, leída con `fcn.0049ec50`) y pisa solo los campos que cambiaron. Los bytes 0x21 y 0x22 viajan tal cual se escribieron en `this+0x2378`/`0x2379` (`0x4afb46`, `0x4afee2`).
- **Ojo**: en las dos rutas de pantalla, y también al cambiar el intervalo (`0x45fe93`), la vtable+0x294 se llama con los argumentos `(0, 0, 1, …)`. Escribe siempre en la **dirección 0 con byte0 = 0**, o sea el perfil 0, aunque el perfil activo sea otro.
- Intervalo: se lee de `frame_interval_time_edit` con `fcn.004b4990` (entero, **mínimo 60**, y 100 si no hay control). Al editarlo se manda enseguida un `01`/`06`/`02`, sin volver a subir cuadros (`fcn.004b4b20`, `0x45fe69`..`0x45fead`). El valor también se guarda en el JSON `FrameIntervalTime` (`fcn.00451c70`). La UI dice "ms".

## 6. Límites

- Cuadros: `≤ devinfo[0x23]` según el teclado. El editor permite hasta 80 y el archivo JSON hasta 25. Con más de 50 la app avisa y alarga la espera de lectura.
- Con la dirección de 24 bits y 64 KiB por cuadro, entrarían hasta 256 cuadros. El límite real lo pone el teclado.
- Intervalo: entre 60 y 65 535 ms (u16). La app no pone máximo.
- Conexión: solo por cable (`0x511b`). Por 2.4G (`0x511c`) la app se niega antes de mandar nada (`this+0xec8`, que se prende en `fcn.00466920`, `0x466db6`, junto con `fcn.00484790(2)`).

## 7. Restaurar o resetear

- No hay un comando específico para la pantalla.
- El botón `device_reset_btn` (`fcn.0046f0a0`) hace lo siguiente:
  1. Llama a la vtable+0x28c → `0x49f6b0` → vtable+0x288 = `fcn.0049f700`. Esa función reescribe la tabla de teclas y la config por defecto.
  2. Prende `0x6f70a4 = 1`.
  3. Recarga `ScreenFrame.json` (`fcn.004b2310`). El que viene por defecto trae **1 cuadro todo negro**.
  4. Si la pestaña de pantalla está elegida, sube ese cuadro con `fcn.004af900`, con **`cfg[0x21]=1` y `cfg[0x22]=0`** (`0x46f3ec`).
- Suposición: mandar la cantidad de cuadros en 0 hace que el teclado vuelva a su animación o reloj de fábrica.
- Los otros comandos que figuraban sin documentar:
  - `0xAA` (`fcn.00484500`): verificación de enlace. Solo se manda en 2.4G (`+0x64c`) y está OK si `resp[8] == 0xFF`.
  - `0x0B` (`fcn.004838b0`, llamado desde `fcn.004ad400` ← `fcn.004a3580`, el modo de luz 0x13 "Custom"): escribe los colores por tecla del modo Custom en la memoria del teclado. Es el "upload" que MECHANICS.md no encontró.
  - `0x17` (`fcn.00482c60`, desde `fcn.004bb6b0`): sube datos de `ShootData_*.Shoot` y `macro.config`, de a 56 bytes.
  - `0x1A` (`fcn.00484310`): lee N bytes en una dirección (`0x493e90`, `0x49f1d0`).
  - `0x1C` (`fcn.00482220`, desde `fcn.004ca3d0` ← `fcn.00463100`): sin datos. Uso sin identificar, no tiene que ver con la pantalla.

## 8. Qué está confirmado y qué es suposición

**Confirmado en el código** (desensamblado o decompilado, con direcciones):
- Formato del paquete, la suma de control y el reintento por eco del byte 3.
- Que la subida es `01 → [01, 06 cfg, 02] → 23 → 21… → 02`.
- `0x21`: largo en el byte 4, dirección de 24 bits LE en los bytes 5–7, 56 bytes por paquete, dirección global, `Sleep(500)` después del primer paquete, corte si la respuesta trae `FF`/`FE`.
- `0x23` sin datos, mandado justo antes de los datos.
- Conversión RGB565 `R5 G6 B5` con byte alto primero, orden fila por fila, relleno de cada cuadro a un múltiplo de 32 KiB y cuadros pegados uno detrás del otro.
- `cfg[0x21]` = 2 para animación y 1 para un cuadro. `cfg[0x22]` = cantidad de cuadros. `cfg[0x2b..0x2c]` = intervalo u16 LE.
- W, H, máximo de cuadros y bandera de rotación salen de `devinfo[0x1f]`, `[0x20]`, `[0x23]` y `[0x24]`.
- La subida solo funciona por cable.
- Intervalo mínimo de 60 en la UI.
- El reset sube el cuadro por defecto con cantidad 0.

**Suposición o inferencia** (falta captura USB o probar):
- **240×135**. Sale del JSON por defecto, del paso `0x780` y de la UI. El teclado lo informa en `devinfo`, así que leerlo con `0x03` lo confirma sin riesgo.
- Que el intervalo esté en **milisegundos** del lado del teclado. La UI dice ms, pero el firmware podría usar otra unidad.
- Qué hace `0x23` (¿borrar la flash?) y para qué es la espera de 500 ms.
- Qué pasa con `cfg[0x21]` en 0 u otros valores (¿reloj?), y si con `cfg[0x22] = 0` vuelve la animación de fábrica.
- Si importa escribir la config en la dirección 0 (perfil 0) o si sirve la del perfil activo.
- Si el teclado gira la imagen o espera el panel "acostado": depende de `devinfo[0x24]`.
- Si el relleno tiene que ir en 0 o da igual.

**Preguntas que resolvería una captura USB** (usbmon en una VM con Windows y la app oficial):
1. Los 37 bytes de `devinfo`, sobre todo `0x1f`, `0x20`, `0x22`, `0x23` y `0x24`.
2. El contenido real de las respuestas a `0x23` y `0x21`, y cuánto tarda el primer `0x21`.
3. El bloque de config que se manda en una subida (ver bytes `0x21`, `0x22`, `0x2b`, `0x2c` y `0x2e`).
4. Qué muestra la pantalla con `cfg[0x21]` en 0, 1 y 2, y con `cfg[0x22]` en 0.

## 9. Script de referencia

`k708_pantalla.py`, en esta carpeta, arma la secuencia completa a partir de un GIF o una imagen. **Por defecto solo imprime los paquetes** (simulacro) y no abre ningún dispositivo. Tiene un modo de envío detrás de dos banderas explícitas, `--enviar /dev/hidrawN --si-estoy-seguro`, que **nunca se probó**. Antes de usarlo hay que confirmar los puntos de la sección 8.
