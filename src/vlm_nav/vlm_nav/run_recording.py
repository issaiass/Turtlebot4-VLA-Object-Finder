"""One MCAP recording per agent run (plan 29-B; no ROS imports, the recorder is the `ros2 bag record` program).

The recording starts when the agent run starts and stops when it ends. The file is the evidence; the run index only
points at it: the folder `<store>/mcap/<name>/` holds the MCAP file, and `<store>/recordings/<name>.json` holds its
path, size, SHA-256 and topics, from which the index is rebuilt. A recording that fails never fails the mission.

The recording holds raw camera frames: faces are NOT blurred in it (they are in photos and reports). It is not served
by the gateway; it is deleted with the other data after RETENTION_DAYS.
"""

import hashlib
import os
import signal
import subprocess
import time
from pathlib import Path

from vlm_nav import runindex

# Camera colour and depth, odometry, TF, the map, the Nav2 plan (plan 29-B.1), with the camera info a viewer needs to
# show the depth, and the AMCL pose.
TOPICS = ("/camera/color/image_raw", "/camera/aligned_depth/image_raw", "/camera/color/camera_info", "/odom",
          "/tf", "/tf_static", "/map", "/plan", "/amcl_pose")
MCAP_FOLDER = "mcap"
STOP_SECONDS = 30.0  # SIGINT lets the recorder close the file; after this it is killed
START_SECONDS = 3.0  # the recorder is given this long to stay alive before the run goes on


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


class RunRecording:
    """Record `topics` for one mission. Use as a context manager; `record` is the sidecar dict once it has stopped."""

    def __init__(self, store, mission_id, topics=TOPICS, launcher=subprocess.Popen, clock=time.time,
                 ros2="ros2", stop_seconds=STOP_SECONDS, start_seconds=START_SECONDS, signal_group=os.killpg):
        self.store = Path(store)
        self.mission_id = mission_id
        self.topics = tuple(topics)
        self.launcher = launcher
        self.clock = clock
        self.ros2 = ros2
        self.stop_seconds = stop_seconds
        self.start_seconds = start_seconds
        self.signal_group = signal_group  # (pid, signal): the recorder runs in its own process group
        self.process = None
        self.name = None
        self.started_at = None
        self.record = None
        self.error = None

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *_):
        self.stop()
        return False

    def start(self):
        """Start the recorder. On any failure `error` says why and the run goes on without a recording."""
        self.started_at = self.clock()
        self.name = f"{self.mission_id}_{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(self.started_at))}"
        folder = self.store / MCAP_FOLDER
        try:
            folder.mkdir(parents=True, exist_ok=True)
            command = [self.ros2, "bag", "record", "--storage", "mcap", "--storage-preset-profile", "zstd_fast",
                       "--output", str(folder / self.name), "--topics", *self.topics]
            self.process = self.launcher(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                         start_new_session=True)
            if self.start_seconds:
                try:
                    self.process.wait(timeout=self.start_seconds)  # still running after this: it started
                except subprocess.TimeoutExpired:
                    return
                self.error = f"the recorder exited at once (code {self.process.returncode})"
                self.process = None
        except OSError as error:
            self.error = f"the recorder did not start: {error}"
            self.process = None

    def stop(self):
        """Stop the recorder, hash the file, keep and index the sidecar. Returns the record, or None."""
        process, self.process = self.process, None
        if process is None:
            return None
        try:
            self.signal_group(process.pid, signal.SIGINT)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            process.wait(timeout=self.stop_seconds)
        except subprocess.TimeoutExpired:
            self.signal_group(process.pid, signal.SIGKILL)
            process.wait()
            self.error = "the recorder did not stop in time and was killed; the file may be cut short"
        files = sorted((self.store / MCAP_FOLDER / self.name).glob("*.mcap"))
        if not files:
            self.error = (self.error + "; " if self.error else "") + "no MCAP file was written"
            return None
        path = files[0]
        self.record = {"mission_id": self.mission_id, "name": self.name, "path": str(path.relative_to(self.store)),
                       "sha256": sha256_file(path), "bytes": path.stat().st_size, "storage": "mcap",
                       "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.started_at)),
                       "ended_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.clock())),
                       "topics": list(self.topics)}
        runindex.add_recording(self.store, self.record)
        return self.record
