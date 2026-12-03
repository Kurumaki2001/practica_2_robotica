"""
Nodo de ROS 2 que corrige la distorsión de la imagen de la cámara.

Lee los parámetros intrínsecos de la calibración (la matriz de la cámara K y
los coeficientes de distorsión D) del YAML que genera camera_calibration y,
con ellos, calcula una sola vez los mapas de corrección de OpenCV. Después se
suscribe a la imagen de la cámara, la convierte en una imagen de OpenCV con
cv_bridge, le quita la distorsión con cv2.remap y la publica en otro topic para
verla al lado de la original.

Si se le da una carpeta en el parámetro snapshot_directory, guarda además la
primera pareja de imágenes original/corregida para poder compararlas.
"""

import os

from ament_index_python.packages import get_package_share_directory
import cv2
from cv_bridge import CvBridge, CvBridgeError
import numpy as np
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.logging import get_logger
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
import yaml


PACKAGE_NAME = 'practica2'
NODE_NAME = 'image_rectifier'
CALIBRATION_DIRECTORY = 'config'
CALIBRATION_FILE_NAME = 'camera_calibration.yaml'
DEFAULT_INPUT_TOPIC = '/usb_cam/image_raw'
DEFAULT_OUTPUT_TOPIC = '/usb_cam/image_rectified'
# Recorte de la imagen corregida: con 0 solo quedan píxeles válidos (se pierde
# algo de borde) y con 1 se conserva toda la original (aparecen zonas negras).
DEFAULT_ALPHA = 0.0
OPENCV_ENCODING = 'bgr8'
PUBLISHER_QUEUE_SIZE = 10
WARNING_PERIOD_SEC = 5.0
MAP_TYPE = cv2.CV_16SC2
INTERPOLATION = cv2.INTER_LINEAR
# Cadena vacía: no se guarda ninguna pareja de imágenes.
DEFAULT_SNAPSHOT_DIRECTORY = ''
ORIGINAL_SNAPSHOT_NAME = 'original.png'
RECTIFIED_SNAPSHOT_NAME = 'rectified.png'


def _matrix_from_yaml(entry: dict) -> np.ndarray:
    """
    Convierte una matriz del YAML de calibración de ROS en un array de NumPy.

    Parameters
    ----------
    entry : dict
        Matriz con las claves rows, cols y data (los valores por filas).

    Returns
    -------
    np.ndarray
        Matriz de rows x cols en float64.

    """
    return np.array(entry['data'], dtype=np.float64).reshape(entry['rows'], entry['cols'])


class ImageRectifier(Node):
    """
    Nodo que publica la imagen de la cámara sin distorsión.

    Los mapas de corrección dependen solo de la calibración y del tamaño de la
    imagen, así que se calculan una vez al arrancar. En cada imagen solo se
    aplica cv2.remap.
    """

    def __init__(self) -> None:
        """Carga la calibración, calcula los mapas y crea el publicador y la suscripción."""
        super().__init__(NODE_NAME)

        default_calibration_file = os.path.join(
            get_package_share_directory(PACKAGE_NAME), CALIBRATION_DIRECTORY,
            CALIBRATION_FILE_NAME)
        calibration_file: str = self.declare_parameter(
            'calibration_file', default_calibration_file).value
        alpha: float = self.declare_parameter('alpha', DEFAULT_ALPHA).value
        input_topic: str = self.declare_parameter('input_topic', DEFAULT_INPUT_TOPIC).value
        output_topic: str = self.declare_parameter('output_topic', DEFAULT_OUTPUT_TOPIC).value
        self._snapshot_directory: str = self.declare_parameter(
            'snapshot_directory', DEFAULT_SNAPSHOT_DIRECTORY).value
        # Solo se guarda una pareja: con la primera ya se ve el efecto, y así
        # no se escribe en disco a 30 fps.
        self._snapshot_pending = bool(self._snapshot_directory)

        camera_matrix, distortion, self._image_size = self._load_calibration(calibration_file)
        self._coordinate_map, self._interpolation_map = self._compute_rectification_maps(
            camera_matrix, distortion, self._image_size, alpha)

        self._bridge = CvBridge()

        # Al pasar un entero, el publicador es reliable. rqt_image_view se
        # suscribe en modo reliable y no recibiría nada de uno best effort.
        self._publisher = self.create_publisher(Image, output_topic, PUBLISHER_QUEUE_SIZE)

        # QoS de sensor (best effort): compatible con publicadores reliable y
        # best effort, y si se pierde un fotograma no se reenvía.
        self._subscription = self.create_subscription(
            Image, input_topic, self._on_image, qos_profile_sensor_data)

        width, height = self._image_size
        self.get_logger().info(
            f'Calibración de {width}x{height} cargada de {calibration_file} (alpha={alpha}). '
            f'Leyendo de {input_topic} y publicando en {output_topic}')

    @staticmethod
    def _load_calibration(path: str) -> tuple[np.ndarray, np.ndarray, tuple[int, int]]:
        """
        Lee la calibración del YAML que guarda camera_calibration (ost.yaml).

        Parameters
        ----------
        path : str
            Ruta del fichero de calibración.

        Returns
        -------
        tuple[np.ndarray, np.ndarray, tuple[int, int]]
            Matriz de la cámara K (3x3), coeficientes de distorsión D (1x5 en
            el modelo plumb_bob) y tamaño de la imagen calibrada (ancho, alto).

        """
        with open(path, encoding='utf-8') as calibration_file:
            calibration = yaml.safe_load(calibration_file)

        camera_matrix = _matrix_from_yaml(calibration['camera_matrix'])
        distortion = _matrix_from_yaml(calibration['distortion_coefficients'])
        image_size = (calibration['image_width'], calibration['image_height'])
        return camera_matrix, distortion, image_size

    @staticmethod
    def _compute_rectification_maps(
        camera_matrix: np.ndarray,
        distortion: np.ndarray,
        image_size: tuple[int, int],
        alpha: float,
    ) -> tuple[np.ndarray, np.ndarray]:
        """
        Calcula los mapas que dicen, para cada píxel corregido, de dónde leerlo.

        Parameters
        ----------
        camera_matrix : np.ndarray
            Matriz de la cámara K (3x3) de la calibración.
        distortion : np.ndarray
            Coeficientes de distorsión D de la calibración.
        image_size : tuple[int, int]
            Tamaño de la imagen (ancho, alto).
        alpha : float
            Entre 0 (solo píxeles válidos) y 1 (toda la imagen original).

        Returns
        -------
        tuple[np.ndarray, np.ndarray]
            Los dos mapas que espera cv2.remap: coordenadas e interpolación.

        """
        # Matriz de la cámara para la imagen corregida: al quitar la distorsión
        # los bordes se deforman, y alpha decide cuánto se recorta.
        new_camera_matrix, _ = cv2.getOptimalNewCameraMatrix(
            camera_matrix, distortion, image_size, alpha, image_size)
        # Con una sola cámara no hay rectificación estéreo: R es la identidad (None).
        return cv2.initUndistortRectifyMap(
            camera_matrix, distortion, None, new_camera_matrix, image_size, MAP_TYPE)

    def _on_image(self, msg: Image) -> None:
        """
        Quita la distorsión de la imagen recibida y la publica.

        Parameters
        ----------
        msg : Image
            Imagen publicada por la cámara.

        """
        try:
            image = self._bridge.imgmsg_to_cv2(msg, desired_encoding=OPENCV_ENCODING)
        except CvBridgeError as error:
            self.get_logger().error(f'No se ha podido convertir la imagen: {error}')
            return

        # Si se corta el vídeo de la cámara llegan mensajes vacíos (0x0), y con
        # bgr8 -> bgr8 cv_bridge devuelve None en lugar de lanzar una excepción.
        if image is None or image.size == 0:
            self.get_logger().warning(
                'Llegan imágenes vacías: ¿se ha cortado la cámara?',
                throttle_duration_sec=WARNING_PERIOD_SEC)
            return

        # La calibración solo vale para la resolución con la que se hizo.
        height, width = image.shape[:2]
        if (width, height) != self._image_size:
            self.get_logger().warning(
                f'La imagen es de {width}x{height} y la calibración de '
                f'{self._image_size[0]}x{self._image_size[1]}: no se corrige',
                throttle_duration_sec=WARNING_PERIOD_SEC)
            return

        rectified = cv2.remap(
            image, self._coordinate_map, self._interpolation_map, INTERPOLATION)

        rectified_msg = self._bridge.cv2_to_imgmsg(rectified, encoding=OPENCV_ENCODING)
        # La cabecera se copia para conservar la marca de tiempo y el frame.
        rectified_msg.header = msg.header
        self._publisher.publish(rectified_msg)

        if self._snapshot_pending:
            self._save_snapshot(image, rectified)

    def _save_snapshot(self, original: np.ndarray, rectified: np.ndarray) -> None:
        """
        Guarda la pareja original/corregida en snapshot_directory.

        Si falla la escritura, se avisa y no se vuelve a intentar, para no
        llenar el log con el mismo error en cada imagen.

        Parameters
        ----------
        original : np.ndarray
            Imagen de la cámara tal como llega (BGR).
        rectified : np.ndarray
            La misma imagen sin distorsión (BGR).

        """
        self._snapshot_pending = False
        original_path = os.path.join(self._snapshot_directory, ORIGINAL_SNAPSHOT_NAME)
        rectified_path = os.path.join(self._snapshot_directory, RECTIFIED_SNAPSHOT_NAME)
        try:
            os.makedirs(self._snapshot_directory, exist_ok=True)
        except OSError as error:
            self.get_logger().error(f'No se ha podido crear {self._snapshot_directory}: {error}')
            return

        # cv2.imwrite no lanza excepciones: devuelve False si no puede escribir.
        if cv2.imwrite(original_path, original) and cv2.imwrite(rectified_path, rectified):
            self.get_logger().info(
                f'Pareja original/corregida guardada en {self._snapshot_directory}')
        else:
            self.get_logger().error(
                f'No se ha podido guardar la pareja en {self._snapshot_directory}')


def main(args: list[str] | None = None) -> None:
    """
    Arranca el nodo y lo atiende hasta que se pulsa Ctrl+C.

    Parameters
    ----------
    args : list[str] | None
        Argumentos de línea de comandos para ROS. Si es None, se usan los
        del proceso.

    """
    rclpy.init(args=args)
    try:
        node = ImageRectifier()
    except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError) as error:
        # Sin calibración el nodo no puede hacer nada: se explica y se sale.
        get_logger(NODE_NAME).fatal(
            f'No se ha podido cargar la calibración: {type(error).__name__}: {error}')
        rclpy.try_shutdown()
        return

    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        # Ctrl+C: en Jazzy, rclpy.spin puede salir con cualquiera de las dos.
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
