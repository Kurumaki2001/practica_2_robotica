"""
Launch de la corrección: cámara, rectificador y dos visores.

Incluye camera.launch.py (driver usb_cam y visor de /usb_cam/image_raw) y le
añade el nodo image_rectifier y un segundo rqt_image_view con la imagen
corregida, para comparar las dos a la vez.

Uso:
    ros2 launch practica2 rectification.launch.py video_device:=/dev/video0
    ros2 launch practica2 rectification.launch.py snapshot_directory:=docs/images
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


PACKAGE_NAME = 'practica2'
CAMERA_LAUNCH_FILE = 'camera.launch.py'
DEFAULT_VIDEO_DEVICE = '/dev/video0'
# Cadena vacía: el rectificador no guarda ninguna pareja de imágenes.
DEFAULT_SNAPSHOT_DIRECTORY = ''
RECTIFIED_TOPIC = '/usb_cam/image_rectified'


def generate_launch_description() -> LaunchDescription:
    """
    Describe la cámara, el rectificador y el visor de la imagen corregida.

    Returns
    -------
    LaunchDescription
        Argumentos video_device y snapshot_directory, el launch de la cámara,
        el nodo image_rectifier y un rqt_image_view de la imagen corregida.

    """
    video_device = LaunchConfiguration('video_device')
    snapshot_directory = LaunchConfiguration('snapshot_directory')

    # Se incluye el launch de la cámara en lugar de repetir aquí la
    # configuración del driver: así solo hay un sitio donde cambiarla.
    camera_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(
            get_package_share_directory(PACKAGE_NAME), 'launch', CAMERA_LAUNCH_FILE)),
        launch_arguments={'video_device': video_device}.items(),
    )

    rectifier_node = Node(
        package=PACKAGE_NAME,
        executable='image_rectifier',
        name='image_rectifier',
        output='screen',
        # value_type=str obliga a pasarlo como texto: sin él, launch intentaría
        # interpretar el valor como YAML (un número o un booleano, por ejemplo).
        parameters=[{
            'snapshot_directory': ParameterValue(snapshot_directory, value_type=str),
        }],
    )

    rectified_viewer_node = Node(
        package='rqt_image_view',
        executable='rqt_image_view',
        name='rectified_viewer',
        output='screen',
        arguments=[RECTIFIED_TOPIC],
    )

    return LaunchDescription([
        DeclareLaunchArgument(
            'video_device',
            default_value=DEFAULT_VIDEO_DEVICE,
            description='Dispositivo de la cámara, por ejemplo /dev/video0',
        ),
        DeclareLaunchArgument(
            'snapshot_directory',
            default_value=DEFAULT_SNAPSHOT_DIRECTORY,
            description='Carpeta donde guardar una pareja original/corregida (vacío: no guarda)',
        ),
        camera_launch,
        rectifier_node,
        rectified_viewer_node,
    ])
