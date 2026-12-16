"""Browser bridge; ROS stays in an executor thread, HTTP in bounded workers."""
import collections
import json
import math
import os
import queue
import threading
import time

import cv2
import numpy as np
import rclpy
from cv_bridge import CvBridge
from flask import Flask, Response, jsonify, redirect, request
from rclpy.action import ActionClient
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from rclpy.time import Time
from sensor_msgs.msg import BatteryState, Image, LaserScan
from std_msgs.msg import String
from geometry_msgs.msg import PolygonStamped, PoseStamped, PoseWithCovarianceStamped
from map_msgs.msg import OccupancyGridUpdate
from nav2_msgs.msg import ParticleCloud
from nav_msgs.msg import OccupancyGrid, Odometry, Path
from tf2_ros import Buffer, TransformException, TransformListener
from vlm_nav_msgs.action import VlmNavigate
from vlm_nav_msgs.srv import GetReadiness
from vlm_nav_web import nav_view
from vlm_nav_web.hosts import host_allowed
from vlm_nav_web.nav_view import yaw_of
from werkzeug.serving import make_server


TRAIL_POINTS = 400
TRAIL_STEP_M = 0.05
PLAN_POINTS = 80


def render_map(msg):
    """PNG of an occupancy grid, north up: free light, occupied dark, unknown mid grey."""
    grid = np.array(msg.data, dtype=np.int16).reshape(msg.info.height, msg.info.width)
    image = np.full(grid.shape, 150, dtype=np.uint8)
    image[grid == 0] = 235
    image[grid > 50] = 40
    ok, png = cv2.imencode('.png', np.flipud(image))
    return png.tobytes() if ok else None


class WebBridge(Node):
    def __init__(self):
        # The dashboard needs no simulation clock: handling /clock (about 300 Hz in the simulation) in Python
        # was most of this process's load. Transforms are always read as "latest".
        super().__init__('vlm_web', parameter_overrides=[Parameter('use_sim_time', Parameter.Type.BOOL, False)])
        for key, value in {'bind': '127.0.0.1', 'port': 8000,
                           'color_topic': '/camera/color/image_raw',
                           'depth_topic': '/camera/aligned_depth/image_raw',
                           'request_timeout': 300.0}.items():
            self.declare_parameter(key, value)
        self.cb = ReentrantCallbackGroup()
        self.bridge = CvBridge()
        self.condition = threading.Condition()
        self.jpeg = None
        self.target = None
        self.version = 0
        self.goal_lock = threading.Lock()
        self.goal = None
        self.pending = False
        self.cancel_pending = False
        self.active_token = None
        self.action = ActionClient(self, VlmNavigate, '/vlm_navigate', callback_group=self.cb)
        self.readiness = self.create_client(GetReadiness, '/vlm_nav/readiness', callback_group=self.cb)
        self.create_subscription(Image, self.get_parameter('color_topic').value,
                                 self.on_image, qos_profile_sensor_data)
        self.depth_msg = None  # the latest depth image is only drawn when the page asks for it
        self.create_subscription(Image, self.get_parameter('depth_topic').value,
                                 self.on_depth, qos_profile_sensor_data)
        self.create_subscription(PoseStamped, '/vlm_nav/target_pose', self.on_target, 1)
        # Telemetry for the dashboard: map, pose, speed, plan, battery.
        self.telemetry_lock = threading.Lock()
        self.pose = None
        self.variance = None
        self.speed = {'linear': 0.0, 'angular': 0.0}
        self.battery = None
        self.plan = []
        self.trail = collections.deque(maxlen=TRAIL_POINTS)
        self.map_png = None
        self.map_info = None
        latched = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                             durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(OccupancyGrid, '/map', self.on_map, latched)
        self.create_subscription(PoseWithCovarianceStamped, '/amcl_pose', self.on_amcl, latched)
        self.create_subscription(Odometry, '/odom', self.on_odom, 10)
        self.create_subscription(Path, '/plan', self.on_plan, 10)
        self.create_subscription(BatteryState, '/battery_state', self.on_battery, qos_profile_sensor_data)
        # Nav2 layers. Everything is drawn in the map frame, so TF is needed for the odom and lidar frames.
        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.costmaps = {'global': nav_view.Costmap(), 'local': nav_view.Costmap()}
        self.costmap_png = {}  # layer name -> (version, png bytes)
        self.scan = None
        self.footprint = None
        self.particles = []
        self.detections = nav_view.Detections()
        self.create_subscription(String, '/vlm_nav/detections', self.on_detection, 10)
        for name in self.costmaps:
            self.create_subscription(OccupancyGrid, f'/{name}_costmap/costmap',
                                     lambda msg, name=name: self.on_costmap(name, msg), latched)
            self.create_subscription(OccupancyGridUpdate, f'/{name}_costmap/costmap_updates',
                                     lambda msg, name=name: self.on_costmap_update(name, msg), 10)
        self.create_subscription(LaserScan, '/scan', self.on_scan, qos_profile_sensor_data)
        self.create_subscription(PolygonStamped, '/local_costmap/published_footprint', self.on_footprint, 10)
        self.create_subscription(ParticleCloud, '/particle_cloud', self.on_particles, qos_profile_sensor_data)

    def on_detection(self, msg):
        with self.telemetry_lock:
            self.detections.add(msg.data, time.monotonic())

    def frame_in_map(self, frame):
        """Pose (x, y, yaw) of a frame in the map frame, latest transform, or None when TF does not have it."""
        if frame == 'map':
            return (0.0, 0.0, 0.0)
        try:
            transform = self.tf_buffer.lookup_transform('map', frame, Time()).transform
        except TransformException:
            return None
        return (transform.translation.x, transform.translation.y, yaw_of(transform.rotation))

    def on_costmap(self, name, msg):
        origin = msg.info.origin
        with self.telemetry_lock:
            self.costmaps[name].full(data=msg.data, width=msg.info.width, height=msg.info.height,
                                     resolution=msg.info.resolution,
                                     origin=(origin.position.x, origin.position.y, yaw_of(origin.orientation)),
                                     frame=msg.header.frame_id)

    def on_costmap_update(self, name, msg):
        with self.telemetry_lock:
            self.costmaps[name].update(data=msg.data, x=msg.x, y=msg.y, width=msg.width, height=msg.height)

    def on_scan(self, msg):
        points = nav_view.scan_points(ranges=msg.ranges, angle_min=msg.angle_min,
                                      angle_increment=msg.angle_increment, range_min=msg.range_min,
                                      range_max=msg.range_max)
        with self.telemetry_lock:
            self.scan = (msg.header.frame_id, points)

    def on_footprint(self, msg):
        with self.telemetry_lock:
            self.footprint = (msg.header.frame_id, [(p.x, p.y) for p in msg.polygon.points])

    def on_particles(self, msg):
        step = max(1, len(msg.particles) // nav_view.PARTICLES)
        points = [(round(p.pose.position.x, 3), round(p.pose.position.y, 3)) for p in msg.particles[::step]]
        with self.telemetry_lock:
            self.particles = points

    def nav2_layers(self):
        with self.telemetry_lock:
            metas = {name: (dict(c.meta), c.version) for name, c in self.costmaps.items() if c.meta}
            scan, footprint, particles = self.scan, self.footprint, list(self.particles)
        costmaps = {}
        for name, (meta, version) in metas.items():
            frame = self.frame_in_map(meta.pop('frame'))
            if frame is not None:
                x, y, yaw = nav_view.compose(parent=frame, child=meta.pop('origin'))
                costmaps[name] = meta | {'x': x, 'y': y, 'yaw': yaw, 'version': version}
        layers = {'costmaps': costmaps, 'scan': [], 'footprint': [], 'particles': particles}
        for key, item in (('scan', scan), ('footprint', footprint)):
            if item is not None:
                frame = self.frame_in_map(item[0])
                if frame is not None:
                    layers[key] = nav_view.transform_points(frame=frame, points=item[1])
        return layers

    def costmap_image(self, name):
        """PNG of a costmap, encoded again only when it has changed. None when there is none yet."""
        with self.telemetry_lock:
            costmap = self.costmaps.get(name)
            if costmap is None or costmap.grid is None:
                return None
            version, grid = costmap.version, costmap.grid.copy()
            cached = self.costmap_png.get(name)
        if cached and cached[0] == version:
            return cached[1]
        ok, png = cv2.imencode('.png', nav_view.costmap_colours(grid))
        if not ok:
            return None
        with self.telemetry_lock:
            self.costmap_png[name] = (version, png.tobytes())
        return png.tobytes()

    def on_map(self, msg):
        png = render_map(msg)
        info = msg.info
        with self.telemetry_lock:
            self.map_png = png
            self.map_info = {'resolution': info.resolution, 'width': info.width, 'height': info.height,
                             'origin_x': info.origin.position.x, 'origin_y': info.origin.position.y}

    def on_amcl(self, msg):
        pose = msg.pose.pose
        cov = msg.pose.covariance
        x, y = pose.position.x, pose.position.y
        with self.telemetry_lock:
            self.pose = {'x': x, 'y': y, 'yaw': yaw_of(pose.orientation)}
            self.variance = float(cov[0] + cov[7])
            if not self.trail or math.dist(self.trail[-1], (x, y)) >= TRAIL_STEP_M:
                self.trail.append((round(x, 3), round(y, 3)))

    def on_odom(self, msg):
        with self.telemetry_lock:
            self.speed = {'linear': msg.twist.twist.linear.x, 'angular': msg.twist.twist.angular.z}

    def on_plan(self, msg):
        poses = msg.poses
        step = max(1, len(poses) // PLAN_POINTS)
        points = [(round(p.pose.position.x, 3), round(p.pose.position.y, 3)) for p in poses[::step]]
        with self.telemetry_lock:
            self.plan = points

    def on_battery(self, msg):
        with self.telemetry_lock:
            self.battery = {'percent': None if math.isnan(msg.percentage) else round(msg.percentage * 100, 1),
                            'voltage': msg.voltage}

    def telemetry(self):
        with self.telemetry_lock:
            marks = self.detections.listing(time.monotonic())
            return {'objects': nav_view.merge_marks(marks), 'detections': marks, 'pose': self.pose, 'variance': self.variance, 'speed': self.speed, 'battery': self.battery,
                    'plan': list(self.plan), 'trail': list(self.trail), 'map': self.map_info,
                    'target': self.target}

    def on_target(self, msg):
        self.target = {'frame': msg.header.frame_id, 'x': msg.pose.position.x,
                       'y': msg.pose.position.y}

    def on_depth(self, msg):
        self.depth_msg = msg

    def depth_jpeg(self):
        """JPEG of the latest depth image coloured by distance, with unusable depth marked; None without one."""
        msg = self.depth_msg
        if msg is None or msg.encoding not in ('32FC1', '16UC1'):
            return None
        array = self.bridge.imgmsg_to_cv2(msg, 'passthrough').astype(np.float32)
        if msg.encoding == '16UC1':
            array /= 1000.0
        picture, _ = nav_view.depth_view(array)
        ok, jpeg = cv2.imencode('.jpg', picture, [cv2.IMWRITE_JPEG_QUALITY, 70])
        return jpeg.tobytes() if ok else None

    def on_image(self, msg):
        try:
            image = self.bridge.imgmsg_to_cv2(msg, 'bgr8')
            ok, jpeg = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 75])
            if ok:
                with self.condition:
                    self.jpeg = jpeg.tobytes()
                    self.version += 1
                    self.condition.notify_all()
        except Exception as exc:
            self.get_logger().warning(str(exc), throttle_duration_sec=5)

    def status(self):
        if not self.readiness.service_is_ready():
            return {'ready': False, 'reasons': ['Navigator readiness service unavailable.']}
        event = threading.Event()
        future = self.readiness.call_async(GetReadiness.Request())
        future.add_done_callback(lambda _: event.set())
        if not event.wait(2):
            self.readiness.remove_pending_request(future)
            return {'ready': False, 'reasons': ['Navigator readiness timed out.']}
        try:
            status = json.loads(future.result().status_json)
            status['target'] = self.target
            return status
        except Exception:
            return {'ready': False, 'reasons': ['Invalid readiness response.']}

    def submit(self, prompt):
        with self.goal_lock:
            if self.pending:
                return None
            self.pending = True
            self.cancel_pending = False
            token = object()
            self.active_token = token
        events = queue.Queue(maxsize=64)
        def put(item):
            try:
                events.put_nowait(item)
            except queue.Full:
                # Keep bounded memory while ensuring terminal results are retained.
                try:
                    events.get_nowait()
                except queue.Empty:
                    pass
                events.put_nowait(item)
        if not self.action.server_is_ready():
            with self.goal_lock:
                self.pending = False
            put({'type': 'error', 'message': 'VLM action server unavailable.'})
            return events, token
        goal = VlmNavigate.Goal()
        goal.prompt, goal.max_new_tokens = prompt, 128
        def feedback(msg):
            put({'type': 'feedback', 'status': msg.feedback.status,
                 'text': msg.feedback.token,
                 'distance': msg.feedback.nav_distance_remaining})
        def result_done(future):
            try:
                outcome = future.result()
                result = outcome.result
                put({'type': 'done', 'success': result.success, 'message': result.description,
                     'response': result.full_vlm_response, 'action_status': outcome.status})
            except Exception as exc:
                put({'type': 'error', 'message': str(exc)})
            finally:
                with self.goal_lock:
                    self.goal = None
                    self.pending = False
        def accepted(future):
            try:
                handle = future.result()
                if not handle.accepted:
                    put({'type': 'error', 'message': 'Goal rejected: navigator busy or invalid request.'})
                    with self.goal_lock:
                        self.pending = False
                    return
                with self.goal_lock:
                    self.goal = handle
                    cancel = self.cancel_pending
                handle.get_result_async().add_done_callback(result_done)
                if cancel:
                    handle.cancel_goal_async()
            except Exception as exc:
                put({'type': 'error', 'message': str(exc)})
                with self.goal_lock:
                    self.pending = False
        self.action.send_goal_async(goal, feedback_callback=feedback).add_done_callback(accepted)
        return events, token

    def cancel(self, token=None):
        with self.goal_lock:
            if not self.pending or (token is not None and token is not self.active_token):
                return False
            self.cancel_pending = True
            handle = self.goal
        if handle:
            handle.cancel_goal_async()
        return True


def create_app(node):
    # This server has no page of its own: the dashboard is the Navigator tab of the operator page (the gateway).
    app = Flask(__name__, static_folder=None)
    app.config['MAX_CONTENT_LENGTH'] = 4096

    @app.before_request
    def refuse_foreign_host():
        if not host_allowed(header=request.headers.get('Host'), bind=node.get_parameter('bind').value):
            return jsonify(error='This dashboard answers on this computer only.'), 403
        return None

    @app.get('/')
    def index():
        url = os.environ.get('NAVIGATOR_PAGE_URL', '')
        if url:
            return redirect(url)
        return Response('The dashboard is the Navigator tab of the operator page (the gateway, port 8443). '
                        'This port serves robot data only, and no gateway is configured in this mode.\n',
                        mimetype='text/plain')

    @app.get('/status')
    def status():
        return jsonify(node.status())

    @app.get('/telemetry')
    def telemetry():
        return jsonify(node.telemetry() | node.nav2_layers()), 200, {'Cache-Control': 'no-store'}

    @app.get('/detection/<int:number>.jpg')
    def detection_image(number):
        with node.telemetry_lock:
            image = node.detections.images.get(number)
        if image is None:
            return jsonify(error='That frame is no longer kept.'), 404
        return Response(image, mimetype='image/jpeg')

    @app.get('/depth.jpg')
    def depth_image():
        jpeg = node.depth_jpeg()
        if jpeg is None:
            return jsonify(error='No depth image yet.'), 404
        return Response(jpeg, mimetype='image/jpeg', headers={'Cache-Control': 'no-store'})

    @app.get('/costmap/<name>.png')
    def costmap_png(name):
        png = node.costmap_image(name)
        if png is None:
            return jsonify(error='No costmap yet.'), 404
        return Response(png, mimetype='image/png', headers={'Cache-Control': 'no-cache'})

    @app.get('/map.png')
    def map_png():
        with node.telemetry_lock:
            png = node.map_png
        if png is None:
            return jsonify(error='No map yet.'), 404
        return Response(png, mimetype='image/png', headers={'Cache-Control': 'no-cache'})

    @app.get('/video_feed')
    def video():
        def frames():
            version = -1
            while rclpy.ok():
                with node.condition:
                    node.condition.wait_for(lambda: node.version != version, timeout=2)
                    jpeg, version = node.jpeg, node.version
                if jpeg:
                    yield b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + jpeg + b'\r\n'
        return Response(frames(), mimetype='multipart/x-mixed-replace; boundary=frame')

    @app.post('/infer')
    def infer():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or not isinstance(payload.get('prompt'), str):
            return jsonify(error='A string prompt is required.'), 400
        prompt = payload['prompt'].strip()
        if not prompt or len(prompt) > 512:
            return jsonify(error='Prompt must contain 1–512 characters.'), 400
        submission = node.submit(prompt)
        if submission is None:
            return jsonify(error='A request is already active.'), 409
        events, token = submission
        def stream():
            deadline = time.monotonic() + node.get_parameter('request_timeout').value
            try:
                while time.monotonic() < deadline:
                    try:
                        item = events.get(timeout=1)
                    except queue.Empty:
                        yield json.dumps({'type': 'heartbeat'}) + '\n'
                        continue
                    yield json.dumps(item) + '\n'
                    if item['type'] in ('done', 'error'):
                        return
                node.cancel(token)
                yield json.dumps({'type': 'error', 'message': 'Request timed out; cancellation requested.'}) + '\n'
            finally:
                # Closing the browser stream requests cancellation of the active goal.
                node.cancel(token)
        return Response(stream(), mimetype='application/x-ndjson', headers={'Cache-Control': 'no-store'})

    @app.post('/cancel')
    def cancel():
        return jsonify(cancellation_requested=node.cancel())

    return app


def main(args=None):
    rclpy.init(args=args)
    node = WebBridge()
    executor = SingleThreadedExecutor()  # callbacks are short; the multi-threaded one doubled the load
    executor.add_node(node)
    worker = threading.Thread(target=executor.spin, daemon=True)
    worker.start()
    server = make_server(node.get_parameter('bind').value, node.get_parameter('port').value,
                         create_app(node), threaded=True)
    node.get_logger().info(f'Browser UI: http://{node.get_parameter("bind").value}:{node.get_parameter("port").value}')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        executor.shutdown()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
