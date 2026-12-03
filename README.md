# practica_2_robotica

Práctica 2 de Robótica y Automatización Inteligente (Máster en Computación y Sistemas Inteligentes, Universidad de Deusto): ingesta, calibración y procesamiento de imágenes con ROS 2 Jazzy.

El driver `usb_cam` publica las imágenes de la cámara en un topic de ROS 2. Un nodo suscrito a ese topic guarda 10 imágenes consecutivas distintas entre sí. La cámara se calibra con el paquete `camera_calibration` y otro nodo aplica esa calibración con OpenCV para publicar la imagen sin distorsión. Los dos nodos convierten los mensajes `Image` a imágenes de OpenCV con `cv_bridge`.

## Estado

| Parte | Estado |
|---|---|
| Publicador de imágenes con `usb_cam` (`camera.launch.py`) | Hecho |
| Suscriptor que guarda 10 imágenes distintas (`image_ingestor`) | Hecho |
| Calibración con `camera_calibration` (`camera_calibration.yaml`) | Hecho |
| Aplicación de la calibración con OpenCV y `cv_bridge` (`image_rectifier`) | Hecho |
| Opcional: `usb_cam` publica la calibración en `/usb_cam/camera_info` | Hecho |
| Opcional: launch con cámara, rectificador y dos visores (`rectification.launch.py`) | Hecho |
| Opcional: comprobación de la calibración con `cameracheck` | Hecho |

## Estructura del repositorio

```
practica_2_robotica/
├── README.md
├── .gitignore                    # Ignora __pycache__/, *.pyc y data/
├── data/                         # Imágenes guardadas por image_ingestor (no se suben al repositorio)
├── docs/images/                  # Pareja original/corregida que se muestra en este README
└── practica2/                    # Paquete ROS 2 de tipo ament_python
    ├── package.xml               # Nombre, versión y dependencias del paquete
    ├── setup.py                  # Instalación; en entry_points se registran los ejecutables
    ├── setup.cfg                 # Dónde se instalan los ejecutables para que ros2 run los encuentre
    ├── resource/practica2        # Marcador vacío para que ROS 2 encuentre el paquete
    ├── config/
    │   ├── usb_cam_params.yaml       # Parámetros del driver usb_cam
    │   └── camera_calibration.yaml   # Calibración de la cámara (ost.yaml de camera_calibration)
    ├── launch/
    │   ├── camera.launch.py          # usb_cam y visor de la imagen original
    │   └── rectification.launch.py   # Lo anterior, el rectificador y un visor de la imagen corregida
    ├── test/                     # Tests de estilo (flake8, pep257) y de copyright
    └── practica2/                # Módulo Python con el código
        ├── __init__.py
        ├── image_ingestor.py         # Nodo que guarda 10 imágenes distintas
        └── image_rectifier.py        # Nodo que corrige la distorsión
```

## Requisitos

- El entorno Docker de la asignatura ([ros2_mucsi_26_27](https://github.com/ignacioDeusto/ros2_mucsi_26_27)), con ROS 2 Jazzy, `usb_cam`, `cv_bridge`, `rqt_image_view` y OpenCV.
- Este repositorio clonado dentro de su espacio de trabajo, en `ros_workspace/src/`.
- El paquete `camera_calibration`, que no viene en el contenedor. Hay que instalarlo una vez (y otra vez si se reconstruye el contenedor):

  ```bash
  sudo apt update && sudo apt install -y ros-jazzy-camera-calibration
  ```

- Acceso a la cámara desde el contenedor. Para saber qué dispositivo es: `ls /dev/video*`.

## Compilación

Dentro del contenedor:

```bash
cd ~/ros_workspace
colcon build --packages-select practica2
source install/setup.bash
```

Hay que recompilar después de cualquier cambio, porque los ficheros de `config/` y `launch/` se usan desde la carpeta de instalación.

## Ejecución

1. Publicar y ver la cámara:

   ```bash
   ros2 launch practica2 camera.launch.py video_device:=/dev/video0
   ```

2. Con la cámara publicando, guardar 10 imágenes distintas, desde la raíz de este repositorio:

   ```bash
   cd ~/ros_workspace/src/practica_2_robotica
   ros2 run practica2 image_ingestor
   ```

3. Ver la imagen original y la corregida a la vez. Este launch arranca también la cámara, así que se usa en lugar del paso 1:

   ```bash
   ros2 launch practica2 rectification.launch.py video_device:=/dev/video0
   ```

Para probar los nodos sin cámara, se puede simular una con imágenes en movimiento:

```bash
ros2 run image_tools cam2image --ros-args -p burger_mode:=true -p width:=640 -p height:=480 \
  -r image:=/usb_cam/image_raw
```

## Publicador de imágenes (`camera.launch.py`)

Arranca el driver `usb_cam` con `config/usb_cam_params.yaml` y abre `rqt_image_view` con la imagen.

| Topic | Tipo | Uso |
|---|---|---|
| `/usb_cam/image_raw` | `sensor_msgs/msg/Image` | Imagen de la cámara (publicación) |
| `/usb_cam/camera_info` | `sensor_msgs/msg/CameraInfo` | Calibración de la cámara (publicación) |

Funcionamiento:

- La cámara se configura a 640×480 y 30 fps. Entrega YUYV y el driver lo convierte a `rgb8`, que `cv_bridge` y `rqt_image_view` entienden directamente.
- El driver publica sus topics con nombres relativos (`image_raw`, `camera_info`). Al lanzarlo en el espacio de nombres `usb_cam`, quedan en `/usb_cam/...`.
- El argumento `video_device` sobrescribe el dispositivo del YAML. En la lista de parámetros, el diccionario va después del fichero, por eso tiene prioridad.
- `camera_info_url` apunta a `package://practica2/config/camera_calibration.yaml`, así que el driver publica la calibración en `/usb_cam/camera_info`. Para verla: `ros2 topic echo --once /usb_cam/camera_info`.

## Nodo `image_ingestor`

| Topic | Tipo | Uso |
|---|---|---|
| `/usb_cam/image_raw` | `sensor_msgs/msg/Image` | Imagen de la cámara (suscripción) |

Funcionamiento:

- Convierte cada `Image` a OpenCV con `cv_bridge` y la compara en escala de grises con todas las ya guardadas.
- Solo la guarda si la diferencia absoluta media por píxel (0-255) supera `min_difference` con cada una. Así las 10 imágenes son distintas entre sí, y el ruido del sensor no basta para que dos fotogramas de una escena quieta cuenten como diferentes.
- Para que se llenen las 10, hay que mover la cámara o algo delante de ella. Al terminar, el nodo se cierra solo.
- Las imágenes quedan en `data/images/<AAAA-MM-DD_hh-mm-ss>/image_01.png` … `image_10.png`, con la fecha y la hora de España (`Europe/Madrid`).

| Parámetro | Por defecto | Significado |
|---|---|---|
| `image_topic` | `/usb_cam/image_raw` | Topic de entrada |
| `images_to_save` | `10` | Número de imágenes que se guardan |
| `min_difference` | `5.0` | Diferencia media mínima (0-255) con cada imagen guardada |
| `output_directory` | `data/images` | Carpeta de salida (relativa a donde se lanza) |

Ejemplo: `ros2 run practica2 image_ingestor --ros-args -p min_difference:=10.0`

## Calibración de la cámara

### Cómo se ha calibrado

Con `cameracalibrator` (paquete `camera_calibration`) y un tablero de ajedrez sobre una superficie plana:

- Tablero: 9×7 cuadros, es decir, 8×6 esquinas interiores (`--size 8x6`).
- Lado del cuadro, medido con regla: 15 mm (`--square 0.015`).

Con la imagen de la cámara publicada en `/usb_cam/image_raw`, en otro terminal:

```bash
ros2 run camera_calibration cameracalibrator --size 8x6 --square 0.015 \
  --ros-args -r image:=/usb_cam/image_raw -p camera:=/usb_cam
```

Se mueve el tablero por toda la imagen (izquierda y derecha, arriba y abajo, cerca y lejos, e inclinado) hasta que las barras X, Y, Size y Skew están en verde. Después se pulsa **CALIBRATE** y luego **SAVE**, que deja en `/tmp/calibrationdata.tar.gz` las imágenes usadas y el fichero `ost.yaml`. Ese fichero se ha copiado como [`practica2/config/camera_calibration.yaml`](practica2/config/camera_calibration.yaml).

### Resultado

Imagen de 640×480 y modelo de distorsión `plumb_bob`:

| Parámetro | Valor |
|---|---|
| fx, fy | 493,39 · 491,29 px |
| cx, cy | 320,02 · 243,60 px |
| D (k1, k2, p1, p2, k3) | 0,0849 · −0,1882 · 0,0037 · 0,0006 · 0 |

### Comprobación

`cameracheck`, del mismo paquete, detecta el tablero en la imagen **ya corregida** por `image_rectifier` y calcula dos errores en cada fotograma:

- **Reproyección:** distancia media entre las esquinas detectadas y las que predice el modelo calibrado.
- **Linealidad:** cuánto se desvían de una recta las esquinas de cada fila del tablero. Si queda distorsión, las filas se curvan y este error sube.

```bash
ros2 run camera_calibration cameracheck --size 8x6 --square 0.015 --ros-args \
  -r monocular/image_rect:=/usb_cam/image_rectified \
  -r monocular/camera_info:=/usb_cam/camera_info
```

| Error RMS (315 fotogramas) | Media | Mínimo | Máximo |
|---|---|---|---|
| Reproyección | **0,205 px** | 0,182 px | 0,232 px |
| Linealidad | **0,226 px** | 0,206 px | 0,250 px |

Los dos quedan muy por debajo de 0,5 px, lo que indica una buena calibración y que `image_rectifier` la aplica bien. `cameracheck` usa la matriz de proyección P del fichero, y la matriz que calcula el nodo con `alpha=0` coincide con ella.

## Nodo `image_rectifier`

| Topic | Tipo | Uso |
|---|---|---|
| `/usb_cam/image_raw` | `sensor_msgs/msg/Image` | Imagen de la cámara (suscripción) |
| `/usb_cam/image_rectified` | `sensor_msgs/msg/Image` | Imagen sin distorsión (publicación) |

Funcionamiento:

- Al arrancar, lee la matriz de la cámara K y los coeficientes de distorsión D de `camera_calibration.yaml`.
- Con ellos calcula **una sola vez** los mapas de corrección (`cv2.getOptimalNewCameraMatrix` y `cv2.initUndistortRectifyMap`). Los mapas solo dependen de la calibración y del tamaño de la imagen, así que en cada imagen solo queda aplicar `cv2.remap`, que es mucho más rápido que `cv2.undistort`.
- Convierte cada `Image` a OpenCV con `cv_bridge` (`imgmsg_to_cv2`), la corrige, la vuelve a convertir con `cv2_to_imgmsg` y la publica con la misma cabecera que la original, es decir, con la misma marca de tiempo y el mismo `frame_id`.
- La suscripción usa la QoS de sensor (*best effort*), compatible con cualquier publicador. El publicador es *reliable*, porque `rqt_image_view` se suscribe así y no recibiría nada de uno *best effort*.
- La calibración solo vale para la resolución con la que se hizo (640×480). Si llega una imagen de otro tamaño, el nodo avisa y no la corrige.
- Si no puede cargar la calibración, lo explica en el log y se cierra.

| Parámetro | Por defecto | Significado |
|---|---|---|
| `calibration_file` | `share/practica2/config/camera_calibration.yaml` | YAML de la calibración |
| `input_topic` | `/usb_cam/image_raw` | Imagen de entrada |
| `output_topic` | `/usb_cam/image_rectified` | Imagen corregida |
| `alpha` | `0.0` | 0: recorta para dejar solo píxeles válidos; 1: conserva toda la imagen (con bordes negros) |
| `snapshot_directory` | `''` | Si no está vacío, guarda ahí la primera pareja `original.png` / `rectified.png` |

### Resultado

Pareja guardada por `image_rectifier` con `-p snapshot_directory:=docs/images`, apuntando la cámara al tablero:

| Original | Corregida |
|---|---|
| ![Original](docs/images/original.png) | ![Corregida](docs/images/rectified.png) |

Con esta cámara la distorsión es pequeña: la diferencia se aprecia sobre todo en los bordes y en las líneas rectas.

## Ficheros launch

- `camera.launch.py` arranca `usb_cam` y un `rqt_image_view` con `/usb_cam/image_raw`. Argumento: `video_device` (por defecto `/dev/video0`).
- `rectification.launch.py` incluye `camera.launch.py` y le añade `image_rectifier` y un segundo `rqt_image_view` con `/usb_cam/image_rectified`, para comparar las dos imágenes a la vez. Argumentos: `video_device` y `snapshot_directory` (por defecto vacío: no guarda imágenes).

## Calidad del código

```bash
cd ~/ros_workspace
colcon test --packages-select practica2
colcon test-result --verbose
```

Los tests comprueban PEP 8 con `flake8` (comillas simples, líneas de 99 caracteres como máximo y orden de imports) y el formato de los docstrings con `pep257`.

## Limitaciones conocidas

- **Una calibración por cámara y resolución.** `camera_calibration.yaml` solo vale para la cámara con la que se hizo y a 640×480. Con otra cámara u otra resolución hay que volver a calibrar.
- **Bordes recortados.** Con `alpha=0`, la imagen corregida se amplía un poco para no mostrar zonas sin datos, y se pierde parte del borde. Con `alpha=1` se conserva todo el campo de visión, a cambio de bordes negros.
- **Distorsión pequeña.** La lente tiene poca distorsión, así que la diferencia entre la imagen original y la corregida es sutil a simple vista. La mejora se mide mejor con `cameracheck` que comparando las imágenes.
