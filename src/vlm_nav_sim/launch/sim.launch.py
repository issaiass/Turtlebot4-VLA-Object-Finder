"""Official TurtleBot 4 warehouse assets with a CPU navigation sensor preset."""
from pathlib import Path

import yaml
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, OpaqueFunction, Shutdown
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from vlm_nav.camera_check import perturbed_urdf


def objects_in(context, share):
    """The object entries of the objects file. A bare name is looked up in config/; a path is used as it is."""
    name = LaunchConfiguration('objects').perform(context)
    path = Path(name) if Path(name).is_absolute() else share/'config'/name
    entries = yaml.safe_load(path.read_text())['objects']
    for entry in entries:
        if not (share/'worlds'/f"{entry['model']}.sdf").is_file():
            raise RuntimeError(f"{path.name}: no model {entry['model']} under worlds/")
    return entries


def tags_in(context, share):
    """The AprilTag boards (config/tags.yaml, or the file named by the launch argument `tags`; empty for none)."""
    name = LaunchConfiguration('tags').perform(context)
    if not name:
        return []
    path = Path(name) if Path(name).is_absolute() else share/'config'/name
    entries = yaml.safe_load(path.read_text())['tags']
    for entry in entries:
        entry['model'] = f"tags/tag36h11_{entry['id']}"
        if not (share/'worlds'/f"{entry['model']}.sdf").is_file():
            raise RuntimeError(f"{path.name}: no board for tag {entry['id']} under worlds/tags/")
    return entries


def launch_scene(context):
    share = Path(get_package_share_directory('vlm_nav_sim'))
    world = share/'worlds'/'warehouse.sdf'
    robot = share/'urdf'/'turtlebot4.urdf'
    if not world.exists() or not robot.exists():
        raise RuntimeError('Warehouse assets are generated during the Docker image build. Rebuild the ROS image.')
    actions = [ExecuteProcess(cmd=['gz', 'sim', '-s', '-r', str(world)], output='screen'),
        Node(package='ros_gz_bridge', executable='parameter_bridge',
             parameters=[{'config_file': str(share/'config/bridge.yaml'), 'use_sim_time': True}], output='screen'),
        Node(package='robot_state_publisher', executable='robot_state_publisher',
             # camera_tf_offset: simulator fault injection for the camera check (plan 34-C.3). Only the transform tree
             # is changed; the camera in Gazebo stays where it is.
             parameters=[{'robot_description': perturbed_urdf(robot.read_text(),
                                                              LaunchConfiguration('camera_tf_offset').perform(context)),
                          'use_sim_time': True}], output='screen')]
    # The command watchdog stands in for base firmware. Without it the base gets no commands, so the simulation
    # does not run without it.
    actions.append(Node(package='vlm_nav', executable='base_watchdog', output='screen',
                        on_exit=Shutdown(reason='the base command watchdog exited')))
    actions.append(Node(package='ros_gz_sim', executable='create',
                        arguments=['-world', 'warehouse', '-name', 'turtlebot4',
                                   '-file', str(robot), '-x', '-3.0', '-y', '-1.0', '-z', '0.02'],
                        output='screen'))
    # Objects placed in the world: a file of model, x, y, yaw (config/objects.yaml, or the file named by the launch
    # argument `objects`). A model is a path under worlds/ without .sdf. Each has collision geometry for the lidar and
    # the costmap. Adding or moving an object is a change to that file only (docs/guide_changed_scene.md).
    for entry in objects_in(context, share) + tags_in(context, share):
        actions.append(Node(package='ros_gz_sim', executable='create',
                            arguments=['-world', 'warehouse', '-file', str(share/'worlds'/f"{entry['model']}.sdf"),
                                       '-x', str(entry['x']), '-y', str(entry['y']), '-z', '0.0',
                                       '-Y', str(entry.get('yaw', 0.0))], output='screen'))
    return actions


def generate_launch_description():
    return LaunchDescription([DeclareLaunchArgument('objects', default_value='objects.yaml'),
                              DeclareLaunchArgument('tags', default_value='tags.yaml'),
                              DeclareLaunchArgument('camera_tf_offset', default_value=''),
                              OpaqueFunction(function=launch_scene)])
