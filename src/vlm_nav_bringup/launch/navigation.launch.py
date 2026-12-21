"""Launch the required Nav2 servers with complete child-costmap YAML scopes."""
import tempfile
from pathlib import Path

import yaml
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, OpaqueFunction, RegisterEventHandler, Shutdown
from launch.event_handlers import OnProcessExit
from launch.substitutions import LaunchConfiguration
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch_ros.actions import Node
from vlm_nav.agent_bridge import restart_needed
from vlm_nav.areas import add_filters, cruise_mps, filter_servers, map_geometry, read_areas, write_masks
from vlm_nav.camera_check import RESULT_FILE, explain, run_at_launch
from vlm_nav.controllers import CONTROLLERS, DEFAULT_CONTROLLER, with_controller
from vlm_nav.pose_source import NAV_POSE_CHOICES, DEFAULT_NAV_POSE, localization_settings


def without_depth_layer(params):
    """A copy of the Nav2 parameters with the depth layer switched off in both costmaps."""
    config = yaml.safe_load(Path(params).read_text(encoding='utf-8'))
    for costmap in ('local_costmap', 'global_costmap'):
        config[costmap][costmap]['ros__parameters']['depth_layer']['enabled'] = False
    with tempfile.NamedTemporaryFile(mode='w', prefix='nav2_', suffix='.yaml', delete=False) as copy:
        yaml.safe_dump(config, copy)
    return copy.name


def with_chosen_controller(params, name):
    """The Nav2 parameter file with the local controller `name` (plan 32-C.1). The default returns the file itself."""
    if name == DEFAULT_CONTROLLER:
        return params
    config = with_controller(yaml.safe_load(Path(params).read_text(encoding='utf-8')), name)
    with tempfile.NamedTemporaryFile(mode='w', prefix=f'nav2_{name}_', suffix='.yaml', delete=False) as copy:
        yaml.safe_dump(config, copy)
    return copy.name


def area_filters(params, share, sim):
    """Nav2 parameters with the keepout and speed filters, and the nodes that serve their masks (plan 30-Z).

    The masks are drawn from the `areas` of zones.yaml on the grid of the map, so the costmaps and the software checks
    use the same rectangles. With no areas the parameters are returned unchanged and no node is added.
    """
    areas = read_areas(share/'config/zones.yaml')
    if not areas.keepout and not areas.slow:
        return params, []
    width, height, resolution, origin = map_geometry(sim/'maps'/'warehouse.yaml')
    config = yaml.safe_load(Path(params).read_text(encoding='utf-8'))
    made = write_masks(areas, tempfile.mkdtemp(prefix='areas_'), width=width, height=height, resolution=resolution,
                       origin=origin, cruise_mps=cruise_mps(config))
    config = add_filters(config, made)
    with tempfile.NamedTemporaryFile(mode='w', prefix='nav2_', suffix='.yaml', delete=False) as copy:
        yaml.safe_dump(config, copy)
    servers = filter_servers(made)
    nodes = [Node(package=package, executable=executable, name=name, parameters=[{'use_sim_time': True, **values}],
                  output='screen') for name, package, executable, values in servers]
    nodes.append(Node(package='nav2_lifecycle_manager', executable='lifecycle_manager',
                      name='lifecycle_manager_costmap_filters', output='screen',
                      parameters=[{'use_sim_time': True, 'autostart': True,
                                   'node_names': [name for name, _package, _executable, _values in servers]}]))
    return copy.name, nodes


def launch_navigation(context):
    share = Path(get_package_share_directory('vlm_nav_bringup'))
    sim = Path(get_package_share_directory('vlm_nav_sim'))
    params = with_chosen_controller(str(share/'config/nav2.yaml'), LaunchConfiguration('controller').perform(context))
    mapping = LaunchConfiguration('mapping').perform(context) == 'true'
    # Plan 37-F: which estimate Nav2 steers by. Mapping has no AMCL and no EKF, so the choice does not apply there.
    pose_source = localization_settings('amcl' if mapping else LaunchConfiguration('nav_pose').perform(context))
    depth_layer = LaunchConfiguration('depth_layer').perform(context) == 'true'
    check_nodes = []
    if not mapping and LaunchConfiguration('camera_check').perform(context) == 'true':
        # Plan 34-C: the camera is checked once before the depth pipeline starts. A camera that fails the check is not
        # trusted for depth: the depth layer is left out of the costmaps and the agent refuses to place sightings.
        result = run_at_launch(share/'config/camera.yaml')
        print(f"[navigation.launch] {explain(result)}", flush=True)
        if not result['passed']:
            depth_layer = False
        check_nodes.append(Node(package='vlm_nav', executable='camera_check', name='camera_check_report',
                          arguments=['--publish', RESULT_FILE], output='screen'))
    if not depth_layer:
        params = without_depth_layer(params)
    nodes = []
    if not mapping:  # the exploration test has no fixed map to draw the masks on
        params, nodes = area_filters(params, share, sim)
    nodes += check_nodes
    names = []
    # Separate processes preserve the params-file for the costmap nodes created
    # internally by planner/controller. ComposableNode extracts only parent params.
    servers = [
        ('map_server', 'nav2_map_server', 'map_server', []),
        ('amcl', 'nav2_amcl', 'amcl', []),
    ]
    if mapping:
        # Exploration test: no fixed map and no AMCL; slam_toolbox builds /map and provides map -> odom.
        servers = []
    for name, package, executable, remap in servers + [
        ('controller_server', 'nav2_controller', 'controller_server', [('cmd_vel','cmd_vel_nav')]),
        ('planner_server', 'nav2_planner', 'planner_server', []),
        ('behavior_server', 'nav2_behaviors', 'behavior_server', [('cmd_vel','cmd_vel_nav')]),
        ('bt_navigator', 'nav2_bt_navigator', 'bt_navigator', []),
        ('velocity_smoother', 'nav2_velocity_smoother', 'velocity_smoother', [('cmd_vel','cmd_vel_nav')]),
        ('collision_monitor', 'nav2_collision_monitor', 'collision_monitor', []),
    ]:
        extra = {'use_sim_time': True}
        if name == 'map_server' and not mapping:
            extra['yaml_filename'] = str(sim/'maps'/'warehouse.yaml')
        if name == 'amcl':
            extra.update(pose_source['amcl'])
        nodes.append(Node(package=package, executable=executable, name=name,
                          parameters=[params, extra], remappings=remap, output='screen'))
        names.append(name)
    if not mapping and (LaunchConfiguration('ekf').perform(context) == 'true' or pose_source['ekf_needed']):
        # The EKF (plan 33-F). By default it publishes no transform and is a second estimate beside AMCL; with
        # nav_pose:=ekf it publishes map -> odom instead of AMCL (plan 37-F), and the pose_source settings say so.
        nodes.append(Node(package='vlm_nav', executable='ekf_inputs', name='ekf_inputs', output='screen'))
        nodes.append(Node(package='robot_localization', executable='ekf_node', name='ekf_filter_node',
                          parameters=[str(share/'config/ekf.yaml')] + ([pose_source['ekf']] if pose_source['ekf'] else []),
                          remappings=[('odometry/filtered', '/ekf/filtered')], output='screen'))
    if not mapping and LaunchConfiguration('apriltag').perform(context) == 'true':
        # Position corrections from AprilTag markers at known places (plan 33-K). Size = the black square of the tag.
        nodes.append(Node(package='apriltag_ros', executable='apriltag_node', name='apriltag',
                          parameters=[{'family': '36h11', 'size': 0.5, 'max_hamming': 0, 'use_sim_time': True}],
                          remappings=[('image_rect', '/camera/color/image_raw'),
                                      ('camera_info', '/camera/color/camera_info')], output='screen'))
        nodes.append(Node(package='vlm_nav', executable='tag_localizer', name='tag_localizer',
                          parameters=[{'tags_file': str(sim/'config/tags.yaml')}], output='screen'))
    slam = []
    if mapping:
        # slam_toolbox activates itself (its own launch file); Nav2's manager cannot bond with it.
        slam = [IncludeLaunchDescription(
            PythonLaunchDescriptionSource(
                str(Path(get_package_share_directory('slam_toolbox'))/'launch/online_async_launch.py')),
            launch_arguments={'slam_params_file': str(share/'config/slam.yaml'), 'use_sim_time': 'true',
                              'autostart': 'true', 'use_lifecycle_manager': 'false'}.items())]
    nodes.append(Node(package='nav2_lifecycle_manager', executable='lifecycle_manager',
                      name='lifecycle_manager_navigation', output='screen',
                      parameters=[{'use_sim_time': True,'autostart': True,'node_names': names}]))
    # The agent bridge is a separate node in this container: the gateway calls it over 127.0.0.1 with the token.
    agent = Node(package='vlm_nav', executable='agent_bridge', name='vlm_agent_bridge', output='screen',
                 arguments=['--zones', str(share/'config/zones.yaml'),
                            '--envelope', str(share/'config/envelope.yaml'), '--nav2', params])
    nodes.append(agent)
    if LaunchConfiguration('foxglove').perform(context) == 'true':
        nodes.append(foxglove_node(LaunchConfiguration('foxglove_teleop').perform(context) == 'true'))
    # A bridge that dies cannot cancel the drive it started: the application is shut down (its container restarts)
    # and the base watchdog stops the robot. A bridge that never started, for example on a bad envelope, does not.
    nodes.append(RegisterEventHandler(OnProcessExit(
        target_action=agent,
        on_exit=lambda event, context: [Shutdown(reason='the agent bridge died')]
        if restart_needed(event.returncode) else [])))
    return slam + nodes + [IncludeLaunchDescription(
        PythonLaunchDescriptionSource(str(share/'launch/app.launch.py')),
        launch_arguments={'params_file': str(share/'config'/('warehouse_mapping.yaml' if mapping else 'warehouse.yaml')),
                          # AMCL (or the new map) assumes the spawn pose; after a restart of this container alone
                          # the robot may be elsewhere.
                          'check_start_position': 'true'}.items())]


# Topics a reviewer may see in Foxglove. Nothing else is offered, and the bridge may not publish, call services or set
# parameters unless foxglove_teleop is true (then only /cmd_vel_teleop, which no base driver listens to: see docs/foxglove.md).
FOXGLOVE_TOPICS = ['^/camera/color/image_raw$', '^/scan$', '^/tf$', '^/tf_static$', '^/map$', '^/amcl_pose$', '^/plan$',
                   '^/odom$', '^/global_costmap/costmap$', '^/local_costmap/costmap$', '^/battery_state$',
                   '^/collision_monitor_state$', '^/global_costmap/published_footprint$']


def foxglove_node(teleop):
    parameters = {'address': '127.0.0.1', 'port': 8765, 'use_sim_time': True, 'topic_whitelist': FOXGLOVE_TOPICS,
                  'capabilities': ['clientPublish'] if teleop else ['connectionGraph'],
                  'client_topic_whitelist': ['^/cmd_vel_teleop$'] if teleop else ['^$']}  # '^$' matches no topic: launch cannot pass an empty list
    return Node(package='foxglove_bridge', executable='foxglove_bridge', name='foxglove_bridge', output='screen',
                parameters=[parameters])


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('mapping', default_value='false', choices=['true', 'false']),
        DeclareLaunchArgument('depth_layer', default_value='true', choices=['true', 'false']),
        DeclareLaunchArgument('ekf', default_value='true', choices=['true', 'false']),
        # Plan 32-C: the local controller. rpp is what the project drives with; dwb and mppi are for the comparison.
        DeclareLaunchArgument('controller', default_value=DEFAULT_CONTROLLER, choices=list(CONTROLLERS)),
        # Plan 37-F: ekf = Nav2 steers by the EKF pose (the EKF publishes map -> odom, AMCL does not).
        DeclareLaunchArgument('nav_pose', default_value=DEFAULT_NAV_POSE, choices=list(NAV_POSE_CHOICES)),
        DeclareLaunchArgument('apriltag', default_value='true', choices=['true', 'false']),
        DeclareLaunchArgument('camera_check', default_value='true', choices=['true', 'false']),
        DeclareLaunchArgument('foxglove', default_value='false', choices=['true', 'false']),
        DeclareLaunchArgument('foxglove_teleop', default_value='false', choices=['true', 'false']),
        OpaqueFunction(function=launch_navigation),
    ])
