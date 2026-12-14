"""Fixed reason codes for every rejected input (plan section 10).

A rejection carries one of these codes, so the web UI, the logs, and the regression tests
can group failures without parsing free text.
"""

TRANSCRIPT_EMPTY = "TRANSCRIPT_EMPTY"
TRANSCRIPT_LOW_CONFIDENCE = "TRANSCRIPT_LOW_CONFIDENCE"
TOOL_UNKNOWN = "TOOL_UNKNOWN"
TOOL_ARG_INVALID = "TOOL_ARG_INVALID"
TOOL_ARG_OUT_OF_BOUNDS = "TOOL_ARG_OUT_OF_BOUNDS"
MISSION_STATE_INVALID = "MISSION_STATE_INVALID"
PLAN_SCHEMA_INVALID = "PLAN_SCHEMA_INVALID"
WAYPOINT_OUT_OF_BOUNDS = "WAYPOINT_OUT_OF_BOUNDS"
WAYPOINT_UNKNOWN_CELL = "WAYPOINT_UNKNOWN_CELL"
WAYPOINT_TOO_CLOSE_TO_WALL = "WAYPOINT_TOO_CLOSE_TO_WALL"
WAYPOINT_UNREACHABLE = "WAYPOINT_UNREACHABLE"
WAYPOINT_IN_KEEP_OUT = "WAYPOINT_IN_KEEP_OUT"  # the stop is inside a no-go area (areas.py, plan 30-Z)
CLASSIFY_SCHEMA_INVALID = "CLASSIFY_SCHEMA_INVALID"
DEPTH_INVALID = "DEPTH_INVALID"
DEPTH_SIZE_IMPLAUSIBLE = "DEPTH_SIZE_IMPLAUSIBLE"  # the measured size cannot be the thing named (plan 10.4)
IMAGE_STALE = "IMAGE_STALE"
PIN_INVALID = "PIN_INVALID"
PIN_RATE_LIMITED = "PIN_RATE_LIMITED"
ROLE_FORBIDDEN = "ROLE_FORBIDDEN"  # a reviewer session tried something that changes the robot or a mission
SEND_NOT_CONFIRMED = "SEND_NOT_CONFIRMED"
RECIPIENT_INVALID = "RECIPIENT_INVALID"
TASK_SCHEMA_INVALID = "TASK_SCHEMA_INVALID"
TASK_TARGET_NOT_FOUND = "TASK_TARGET_NOT_FOUND"
TASK_RELATION_AMBIGUOUS = "TASK_RELATION_AMBIGUOUS"
TASK_LANDMARK_UNKNOWN = "TASK_LANDMARK_UNKNOWN"
TASK_NAVIGATION_FAILED = "TASK_NAVIGATION_FAILED"
TASK_ROTATION_FAILED = "TASK_ROTATION_FAILED"
TASK_SEARCH_TIMEOUT = "TASK_SEARCH_TIMEOUT"
TASK_UNSUPPORTED = "TASK_UNSUPPORTED"
SETTING_INVALID = "SETTING_INVALID"
MODEL_NOT_ON_GPU = "MODEL_NOT_ON_GPU"
POSITION_UNCONFIRMED = "POSITION_UNCONFIRMED"
CAMERA_DATA_MISSING = "CAMERA_DATA_MISSING"  # the start check got no camera info, depth image or transform (34-C)
CAMERA_INTRINSICS_MISMATCH = "CAMERA_INTRINSICS_MISMATCH"  # the camera info is not the expected camera's
CAMERA_EXTRINSICS_MISMATCH = "CAMERA_EXTRINSICS_MISMATCH"  # the camera to base transform is not the expected mount
CAMERA_FLOOR_MISMATCH = "CAMERA_FLOOR_MISMATCH"  # the floor in the depth image is not where the transform puts it
LOCALIZATION_LOST = "LOCALIZATION_LOST"  # AMCL and the odometry disagree: the robot does not know where it is

ALL_CODES = frozenset(value for name, value in dict(globals()).items() if name.isupper() and isinstance(value, str))


class RejectedInput(Exception):
    """An input was refused. `code` is one of ALL_CODES; `message` is for the operator."""

    def __init__(self, code, message):
        if code not in ALL_CODES:
            raise ValueError(f"Unknown reason code: {code}")
        super().__init__(message)
        self.code = code
        self.message = message

    def to_dict(self):
        return {"code": self.code, "message": self.message}
