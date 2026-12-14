# Recording and replaying a rosbag of the depth camera

How to gather a bag of the camera and replay it through the project's depth pipeline, in the simulator and on a real
OAK-D. The simulator part was run (plan 10.5, 2026-12-14). **The real-hardware part has not been run: there is no
camera here.** It is optional, and the steps are written from the tools' documentation, to be checked on the day.

What a bag is used for here: measuring depth error against known distances (docs/depth_accuracy.md did it live in
the simulator) and checking the camera and mount (docs/camera_check.md), from a file that anyone can replay without the
robot.

## What the pipeline reads

| Topic | Type | Used by |
|---|---|---|
| `/camera/aligned_depth/image_raw` | `sensor_msgs/Image`, `32FC1` (metres) or `16UC1` (millimetres) | depth rules, camera check, the depth layer |
| `/camera/color/image_raw` | `sensor_msgs/Image` | detection |
| `/camera/color/camera_info` | `sensor_msgs/CameraInfo` | intrinsics, camera check |
| `/tf`, `/tf_static` | `tf2_msgs/TFMessage` | the camera mount, `base_link` to the optical frame |

The frame of the depth image is `oakd_rgb_camera_optical_frame`, 0.244 m above `base_link` and 0.06 m behind it
(`src/vlm_nav_bringup/config/camera.yaml`).

## In the simulator

The stack must be up (`workshop.sh start`) and no mission running. Place the target, record, and measure:

```bash
# 1. Record (the simulation container): a panel at 9 distances and 2 angles, one bag with truth.json
for f in depth_bag_record depth_accuracy synth_occlusion; do docker compose cp scripts/dev/$f.py simulation:/tmp/$f.py; done
docker compose exec -T simulation bash -lc 'source /opt/ros/jazzy/setup.bash; export PYTHONPATH=$PYTHONPATH:/ws/src/vlm_nav; python3 /tmp/depth_bag_record.py /tmp/depth_bag'
docker compose cp simulation:/tmp/depth_bag artifacts/bag/depth-sim-2026-12-14

# 2. Measure from the bag alone, no simulator (needs rosbag2_py: the ROS container, repository mounted)
docker run --rm --network none --entrypoint bash -u $(id -u):$(id -g) -e HOME=/tmp -v "$PWD":/ws:ro -v /tmp/out:/out vlm-workshop-ros:local -lc \
  'source /opt/ros/jazzy/setup.bash; python3 /ws/scripts/dev/depth_bag_replay.py /ws/artifacts/bag/depth-sim-2026-12-14/bag \
   /ws/artifacts/bag/depth-sim-2026-12-14/truth.json /out/depth_bag.json'
```

`truth.json` lists each case with the true distance, the panel angle and the window of header stamps its frames fall in.
The reference case (no panel) feeds the camera check.

To replay the bag into a running ROS graph, for example to run the real `camera_check` node on it, use a separate
`ROS_DOMAIN_ID` so it does not mix with the simulator:

```bash
ros2 bag play artifacts/bag/depth-sim-2026-12-14/bag --clock &      # /tf_static is republished as recorded
ros2 run vlm_nav camera_check --expected src/vlm_nav_bringup/config/camera.yaml --out /tmp/camera_check.json
```

Recordings of agent missions are made by the gateway (docs/run_recording.md); this one is made by hand because it needs
known distances.

## On a real OAK-D (not run)

1. **Start the driver and find the topics.** On the TurtleBot 4 the OAK-D driver publishes under `/oakd/...`
   (`ros2 topic list | grep -i oak`); with the Luxonis `depthai_ros_driver` they are under `/oak/...`. Note the colour
   image, the depth image, the camera info and the frame names. Check that depth is aligned to the colour image and
   its encoding (`ros2 topic echo --once <depth topic> --field encoding`): `16UC1` is millimetres, `32FC1` metres.
2. **Set up the target.** A flat, matt, light-coloured board larger than the image at the shortest distance, square to the
   camera. Measure from the camera's optical centre (the centre of the colour lens) to the board with a tape or a laser
   measure, at 0.5, 1, 1.5, 2, 3 and 4 m (the OAK-D's usable range is shorter than the simulated one; note where it fails).
   Keep the robot still and the lights steady.
3. **Record one bag per distance**, 10 to 20 seconds each, with the camera's own names:

   ```bash
   ros2 bag record --storage mcap --storage-preset-profile zstd_fast -o oak_1.5m \
     /oakd/rgb/preview/depth /oakd/rgb/preview/image_raw /oakd/rgb/preview/camera_info /tf /tf_static
   ```

   Also record 10 seconds with no target and the floor in view (`oak_reference`): it feeds the camera check.
4. **Replay with the names this project reads.** The topic names differ, so remap them, or change `camera.yaml` and
   the subscriptions:

   ```bash
   ros2 bag play oak_1.5m --clock --remap /oakd/rgb/preview/depth:=/camera/aligned_depth/image_raw \
     /oakd/rgb/preview/image_raw:=/camera/color/image_raw /oakd/rgb/preview/camera_info:=/camera/color/camera_info
   ```

5. **Measure the error.** One bag, one distance, the whole bag counts as one case:

   ```bash
   python3 scripts/dev/depth_bag_replay.py oak_1.5m --distance 1.5 out_1.5m.json
   ```

   `depth_bag_replay.py` reads the topic names listed above. Remap with `ros2 bag convert`, or edit `DEPTH_TOPIC` and
   `INFO_TOPIC` at the top of the script for the camera's own names. Real depth has holes (zero or NaN values); the report
   counts only valid pixels and the patch error is the median of those.
6. **Check the camera.** `camera_check` with the reference bag compares the intrinsics, the mount and the floor with
   `camera.yaml`. That file holds the simulated camera's numbers (320 x 240, fx 221.765) and its tolerances were chosen,
   not measured: expect real values to need review (docs/camera_check.md).
7. **Keep it small and private.** Bags contain camera frames with faces and rooms in them. Do not commit them
   (`*.mcap` is git-ignored); the 30-day retention applies to gateway recordings only.

What the real recording is for: how big the depth error is on real frames, how often the depth is invalid, and whether the
camera check's tolerances are right. Until it is done those stay open (plan 10.5, hardware part, optional).

## Result of the simulator run (2026-12-14)

`depth_bag_record.py` wrote `artifacts/bag/depth-sim-2026-12-14/` (38 MB, 18 cases of 3 to 5 frames and a reference of
6; the bag is git-ignored, `truth.json` and the result are in `artifacts/benchmark/depth-bag-2026-12-14/`). The replay
measured the error from the file alone, in the ROS container with no network and no simulator:

| Angle | 0.5 to 7 m, error at the image centre | Through `project_box` (the agent's value) |
|---|---|---|
| 0 degrees (square-on) | -1.3 to -1.8 mm at every distance | -1.7 mm at 0.5 m to +0.3 mm at 7 m |
| 30 degrees | -1.3 to -5 mm to 3 m, then -48 mm at 4 m growing to -155 mm at 7 m | -6 mm at 0.5 m, -114 mm at 3 m, -228 mm at 5 m, no value at 6 m and beyond |

These match the live measurement of docs/depth_accuracy.md (square-on within 2 mm to 7 m). The camera check run on the
reference frames passed (floor verified: height 4.6 mm, pitch -0.11 degrees).

![Rosbag replay: colour, depth, true and measured distance](media/rosbag_replay.gif)

The GIF (`docs/media/rosbag_replay.gif`, 184 KiB) is made by `scripts/dev/depth_bag_gif.py`: `frames` in the ROS container, `assemble` with Pillow.

Two things the first run showed:
- **Beyond 2.2 m every case read 2.25 m.** An AprilTag board (config/tags.yaml, tag 0) stands 2.2 m ahead of the default
  pose and was in front of the panel. The record script now moves it away and back (`TAG` in the script). A bag of a
  real camera needs the same care: nothing else in the picture at the distance being measured.
- The replay needed `buffer.set_transform_static` for `/tf_static`; the script is fixed.
