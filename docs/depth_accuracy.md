# Depth error against known distances (simulation)

How far the depth image and the agent's depth rule are from the true distance. Result file and table:
`artifacts/benchmark/depth-accuracy-2026-12-13/` (`depth_accuracy.json`, `depth_accuracy.md`).

## Method

`scripts/dev/depth_accuracy.py` runs in the simulation container. A flat panel (6 m wide, 2.5 m high) is put in front of
the camera with Gazebo `create` and `set_pose`; the robot is placed the same way, so there is no localization error. The
true distance is from the camera origin (robot origin plus the mount, x -0.060 m) to the panel's front face along the
optical axis, at 10 distances from 0.3 to 7 m and three panel angles (0, 30, 60 degrees). Five frames per case. Two
readings are compared with the truth: the median of a 21 x 21 pixel patch just above the image centre row (the sensor
itself), and `perception.project_box` on a 60 x 30 pixel box in the same place (the value the agent uses). The box
is above the horizon on purpose: at 4 m and more the floor in front of the panel is in a centred box, it is nearer than
the panel, and the partly-hidden rule correctly refuses it (the first run showed exactly that). Without the panel the line
of sight at the pose was 9.1 m.

`python3 scripts/runtime/depth_accuracy_report.py <json>` writes the table; run the measurement as in the script's header.

## Result

Panel square to the camera (0°): the patch reads 1.8 mm short at 0.5 m and 0.5 mm short at 7 m; the agent's value is within
1.8 mm everywhere from 0.5 to 7 m. Frames do not differ at all (spread 0.0 mm): the simulated depth has no sensor noise.

Panel turned (30° and 60°): the patch stays within 5 mm at 30° and drifts from -48 mm (0.5 m) to -390 mm (7 m) at 60°,
because the 21-pixel patch then spans a range of depths. The agent's value is lower still, -17 mm at 1 m and -258 mm
at 7 m at 30°, and -171 mm at 1 m at 60°, because `project_box` takes the nearest 20% of the box on purpose (a hollow object
such as a chair would otherwise read the wall behind it). At 60° and 3 m or more the rule refuses the box as partly hidden.
At 0.3 m the depth is not valid (below the camera's minimum range): 0% at 60°, 19% at 30°, none at 0°.

Full table: `artifacts/benchmark/depth-accuracy-2026-12-13/depth_accuracy.md`.

## What it does not tell

- The simulated depth sensor is exact and noiseless, so this checks geometry (mount, intrinsics, the agent's rule), not
  sensor error. Real error needs the OAK-D (plan 10.5).
- A flat panel, not the objects in the benchmark. The slanted-surface error is a property of the nearest-20% rule; the
  benchmark's 18 of 18 passes with it, so it is a known bias, not a defect found here.
- One pose and one heading. No error budget for the robot's own localization (that is in `docs/localization_health.md`).
