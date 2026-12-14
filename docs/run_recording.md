# One MCAP recording per run (plan 29-B)

Every agent run through the gateway is recorded to an MCAP file, so a run can be replayed and inspected later in
Foxglove or any MCAP tool. The file is the evidence; the run index only points at it.

## What is recorded

`ros2 bag record --storage mcap --storage-preset-profile zstd_fast` (compressed chunks), started when the agent run starts
and stopped when it ends (finished, paused or stopped), from the gateway container (`run_recording.py`):

| Topic | What |
|---|---|
| `/camera/color/image_raw`, `/camera/aligned_depth/image_raw`, `/camera/color/camera_info` | colour, depth, intrinsics |
| `/odom`, `/amcl_pose` | wheel odometry and the AMCL pose |
| `/tf`, `/tf_static` | the transform tree |
| `/map` | the occupancy grid |
| `/plan` | the Nav2 global plan |

The list is `TOPICS` in `run_recording.py`. `RECORD_RUNS=0` in `.env` turns recording off (default 1).

## Where it goes

- `<store>/mcap/<mission>_<time>/<file>.mcap` (and the bag's `metadata.yaml`).
- `<store>/recordings/<mission>_<time>.json`: path (relative to the store), size, SHA-256, start and end time, topics.
- The run index table `recordings` is filled from that file (the store is `/data` in the gateway container). The index is
  made again from the files by `python3 -m vlm_nav.runindex rebuild`; `runindex recordings [--mission ID]` lists them,
  newest first. `runindex.verify_recording(store, entry)` says whether the file still has its SHA-256.
- The mission's event log gets `recording.saved` (path, SHA-256, size) or `recording.failed` (the reason).

## What a failure does

Nothing to the mission. A recorder that does not start, exits at once, writes no file or does not stop in 30 s (it is then
killed, and the file may be cut short) is noted in the event log; the run goes on and finishes as before.

## Privacy

The recording holds raw camera frames: **faces are not blurred in it** (they are in photos and reports). The gateway does
not serve it; it is a file on the machine. It is deleted with the other data after `RETENTION_DAYS` (default 30), the folder
and its sidecar.

## Live check (2026-12-13, simulation)

The gateway recorded "find the blue barrel" (33 s, finished `done`): 17.4 MiB (2404 messages), about 30 MB a minute
(a 40-minute run, the limit, would be about 1.2 GB; the 30-day retention keeps it from growing without end).

| Topic | Messages |
|---|---|
| `/camera/color/image_raw`, `/camera/aligned_depth/image_raw`, `/camera/color/camera_info` | 65 each (about 2 Hz) |
| `/odom` | 636 |
| `/amcl_pose` | 88 |
| `/tf` / `/tf_static` | 1477 / 1 |
| `/map` / `/plan` | 1 (latched) / 6 |

The sidecar, the `recordings` row and the `recording.saved` event all carry the same SHA-256, and the file still verifies
against it. A copy is in `artifacts/mcap-sample/blue_barrel_run.mcap` (git-ignored).


## Memory with recording on (2026-12-14)

The application container is limited to 2 GiB (plan 29-E.3). A mission of 443 s (`blue-barrel-near`, finished `done`)
with recording on, run through the gateway: **peak 1.116 GiB**, no out-of-memory event, the recording written
(238.7 MB, about 32 MB a minute, SHA-256 in the sidecar). The same mission at 1 GiB had its bridge killed earlier.
Result: `artifacts/benchmark/recording-2gib-2026-12-14/`. One mission only; the 40-minute limit run would make a file of
about 1.3 GB.
## Not done

- **How to open it:** docs/foxglove.md, "Open a recorded run".
- **Not opened in Foxglove by me** (no desktop app here). `ros2 bag info` reads the file and shows the topics above; open
  the sample in Foxglove Studio to finish plan 29-B.3. The 3D view needs the camera and TF topics, which are in it.
- The index and the sidecar are written when the run ends. A gateway that dies during a run leaves the MCAP file without a
  sidecar (and a cut-short file); nothing indexes it until it is done by hand.
- Only agent runs through the gateway are recorded: a run started with the robot agent's own command line is not.
- Disk use is not limited except by retention.
