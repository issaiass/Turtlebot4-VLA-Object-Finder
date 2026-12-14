"""Model contract and calibrated RGB-D geometry, independent of ROS."""

import base64
import contextlib
import json
import math
import re
import socket
import threading
import time
import urllib.error
import urllib.request

import cv2
import numpy as np


RETRY_TEMPERATURE = 0.3


class PerceptionError(ValueError):
    """A sensor or model result cannot be used (for example, invalid depth or a malformed answer)."""

    pass


class ObjectNotFound(PerceptionError):
    """Valid model response indicating absence, rather than invalid geometry."""

    pass


class SensorReason(PerceptionError):
    """A sensor cannot give a usable sighting. `code` is the reason code the journal records."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class TargetBeyondDepth(PerceptionError):
    """The object was seen, but its depth is outside the usable range. Carries the next pose to move to."""

    def __init__(self, message, *, x, y, yaw):
        super().__init__(message)
        self.x, self.y, self.yaw = x, y, yaw


def approach_toward_box(*, robot_xy, robot_yaw, box, fx, cx, step):
    """Point `step` metres ahead of the robot, in the direction of the box centre.

    The camera looks forward along the robot's x axis, and image columns to the right of the principal
    point are clockwise, which is a negative yaw. Returns (x, y, yaw) with yaw facing the box.
    """
    centre_column = (box[0] + box[2]) / 2.0
    bearing = -math.atan2(centre_column - cx, fx)
    heading = robot_yaw + bearing
    x = float(robot_xy[0]) + step * math.cos(heading)
    y = float(robot_xy[1]) + step * math.sin(heading)
    return x, y, heading


class UnusableDetection(PerceptionError):
    """A box needs another view before it can become an approach target."""

    pass


class InferenceUnavailable(UnusableDetection):
    """The model server failed (5xx, timeout or no connection) after a retry: this view is skipped, not the scan."""

    pass


def require_complete_box(box, width, height, sides_only=False):
    # Edge-clipped objects do not provide reliable object extent/foreground.
    # Scan an overlapping view rather than approaching a truncated candidate.
    """Raise UnusableDetection when the box touches the image edge: a partly visible object is not used.

    With `sides_only`, only the left and right edges count. An object taller than the frame (a barrel at
    about 1 m) keeps its full width and its bearing, and its depth is read from the pixels in view.
    """
    x1, y1, x2, y2 = box
    clipped_height = not sides_only and (y1 <= 1 or y2 >= height - 1)
    if x1 <= 1 or x2 >= width - 1 or clipped_height:
        raise UnusableDetection("Detection touches the image boundary; another view is needed.")


# Ollama resizes each image for Qwen3-VL like Qwen's smart_resize: sides become
# multiples of 28 and small images are scaled up to at least 1024*28*28 pixels. The
# model answers in pixels of that resized image, whatever size was sent and even when
# asked for normalized coordinates (measured on Ollama 0.40.10: a 4:3 frame -> 1036x784).
FACTOR, MIN_PIXELS = 32, 1024 * 28 * 28


def model_size(width, height):
    # shortcut: no max_pixels branch; frames above ~3.6 MP would need it.
    """Size the model sees for a width x height image (multiples of FACTOR, at least MIN_PIXELS)."""
    w, h = round(width / FACTOR) * FACTOR, round(height / FACTOR) * FACTOR
    if w * h < MIN_PIXELS:
        beta = math.sqrt(MIN_PIXELS / (width * height))
        w, h = math.ceil(width * beta / FACTOR) * FACTOR, math.ceil(height * beta / FACTOR) * FACTOR
    return w, h


BOX_CONVENTIONS = ("pixels", "normalized")


def read_box(text):
    """Return the four raw numbers of a model answer, or raise PerceptionError/ObjectNotFound."""
    clean = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        data = json.loads(clean)
        if data.get("found") is False:
            raise ObjectNotFound("Requested object was not found.")
        box = data["bbox_2d"] if "bbox_2d" in data else data["bbox"]
        if not isinstance(box, list) or len(box) != 4:
            raise ValueError("bbox must contain four numbers")
        if any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in box):
            raise ValueError("bbox coordinates must be numbers")
        if not all(math.isfinite(x) for x in box):
            raise ValueError("bbox coordinates must be finite")
        return [float(x) for x in box]
    except ObjectNotFound:
        raise
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        # A malformed answer spoils only this view: the search continues from the next view.
        raise UnusableDetection(f"Invalid model detection: {exc}") from exc


def parse_box(text, width, height, sent=None, convention="pixels"):
    """Map a model box to pixels of the width x height camera image.

    convention='pixels': coordinates are pixels of the sent (resized) image, given as
        `sent` (default width x height).
    convention='normalized': coordinates are integers on a 0-1000 scale of the image
        (measured for qwen3-vl:4b-instruct, see docs/validation.md).
    """
    if convention not in BOX_CONVENTIONS:
        raise ValueError(f"Unknown box convention: {convention}")
    x1, y1, x2, y2 = read_box(text)
    if convention == "normalized":
        limit_w, limit_h = 1000.0, 1000.0
    else:
        limit_w, limit_h = sent or (width, height)
    if min(x1, y1, x2, y2) < 0 or x2 > limit_w or y2 > limit_h:
        raise PerceptionError(f"bbox coordinates must lie inside 0..{limit_w:g}x0..{limit_h:g}")
    if x2 <= x1 or y2 <= y1:
        raise PerceptionError("Invalid model detection: bbox must have positive area")
    return (x1 * width / limit_w, y1 * height / limit_h, x2 * width / limit_w, y2 * height / limit_h)


OCCLUSION_GAP_M = 0.6  # a box pixel this much farther than the nearest surface is "behind" it
# Only one connected region of background behind the nearest surface counts as an occluder. Background
# between chair legs forms many small regions; a nearer box hides a single large region.
# Labelled frames (2026-11-29): visible chairs largest region 0.02-0.06; hidden h04 0.22 and fixture 0.41.
OCCLUSION_REGION_SHARE = 0.15
# A farther region is also what shows beside an irregular outline: the wall around a seated person was 21-42% of
# the box (2026-12-04, six frames). The nearest surface then still reaches the top of the box and spans most of
# its width: 0.82-1.00 for those frames, 0.47 and 0.57 for the two labelled hidden chairs.
OUTLINE_WIDTH_SHARE = 0.75
OUTLINE_TOP_SHARE = 0.05
OUTLINE_FLOOR_SHARE = 0.15  # bottom rows left out of the width: floor there is as near as the object's base


def nearest_surface_fills_box(near_mask):
    """True when the largest connected near surface reaches the top of the box and spans most of its width."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(near_mask.astype(np.uint8), connectivity=8)
    if count <= 1:
        return False
    rows_total, columns_total = near_mask.shape
    surface = labels[: max(1, int(rows_total * (1 - OUTLINE_FLOOR_SHARE)))] == 1 + int(np.argmax(stats[1:, 4]))
    rows, columns = np.nonzero(surface)
    if rows.size == 0:
        return False
    width_share = (columns.max() - columns.min() + 1) / columns_total
    return bool(rows.min() <= rows_total * OUTLINE_TOP_SHARE and width_share >= OUTLINE_WIDTH_SHARE)


def project_box(box, depth, intrinsic, max_depth=8.0):
    """Use a coherent foreground surface, including hollow objects such as chairs.

    A box centre can fall between chair/table legs and measure the background.
    Select a substantial connected near-depth surface within the entire box,
    then choose an actual surface pixel near the box centre for back-projection.
    """
    fx, fy, cx, cy = intrinsic
    if not all(math.isfinite(x) for x in intrinsic) or fx <= 0 or fy <= 0:
        raise PerceptionError("Invalid camera intrinsics.")
    h, w = depth.shape
    x1, y1, x2, y2 = box
    left, top = max(0, int(x1)), max(0, int(y1))
    right, bottom = min(w, math.ceil(x2)), min(h, math.ceil(y2))
    roi = depth[top:bottom, left:right]
    valid_mask = np.isfinite(roi) & (roi > 0.15) & (roi < max_depth)
    valid = roi[valid_mask]
    if valid.size < max(12, roi.size // 5):
        raise PerceptionError("Insufficient valid depth at the detected object.")
    # A percentile ignores isolated closer noise while retaining object surfaces
    # that cover a minority of a box containing gaps/background.
    near = float(np.percentile(valid, 20))
    # Two depth layers in one box: a nearer surface hides part of the object, so its position would be the
    # occluder's. Labelled frames (2026-11-28): visible chairs 0.055-0.127; hidden chair 0.41 and 0.28.
    far = valid_mask & (roi > near + OCCLUSION_GAP_M)
    count_far, far_labels, far_stats, _ = cv2.connectedComponentsWithStats(far.astype(np.uint8), connectivity=8)
    largest_far = int(far_stats[1:, cv2.CC_STAT_AREA].max()) if count_far > 1 else 0
    far_share = largest_far / valid.size
    if far_share >= OCCLUSION_REGION_SHARE and not nearest_surface_fills_box(valid_mask & ~far):
        raise UnusableDetection(
            f"Object partly hidden by a nearer surface ({far_share:.0%} of the box is one farther region); "
            "another view is needed."
        )
    band = max(0.10, near * 0.05)
    mask = (valid_mask & (np.abs(roi - near) <= band)).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if count <= 1:
        raise PerceptionError("No coherent foreground depth surface.")
    component = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    area = int(stats[component, cv2.CC_STAT_AREA])
    if area < max(12, valid.size * 0.08):
        raise PerceptionError("No sufficiently large coherent foreground depth surface.")
    rows, columns = np.nonzero(labels == component)
    centre_x, centre_y = (x1 + x2) / 2 - left, (y1 + y2) / 2 - top
    index = int(np.argmin((columns - centre_x) ** 2 + (rows - centre_y) ** 2))
    px, py = int(columns[index]) + left, int(rows[index]) + top
    z = float(np.median(roi[labels == component]))
    return np.array([(px - cx) * z / fx, (py - cy) * z / fy, z])


def approach_goal(object_xy, robot_xy, stand_off):
    """Map point one stand-off distance in front of the object, facing it."""
    delta = np.asarray(object_xy) - np.asarray(robot_xy)
    distance = float(np.linalg.norm(delta))
    if distance <= stand_off + 0.1:
        raise PerceptionError("Object is already inside the approach distance.")
    goal = np.asarray(object_xy) - delta / distance * stand_off
    return float(goal[0]), float(goal[1]), math.atan2(delta[1], delta[0])


# Common warehouse classes and their synonyms. The first word names the class.
CLASS_GROUPS = (
    "person people man woman human worker boy girl",
    "chair seat stool",
    "table desk",
    "shelf shelves shelving rack racks",
    "box boxes crate crates carton container cube cubes block blocks",  # crate: "green cube"
    "pallet pallets",
    "cart trolley",
    "door doorway",
    "forklift",
    "barrel drum",
    "extinguisher",
    "bin trashcan",
    "cone",
)
OTHER_CHOICES = ("wall or floor", "something else")
CHOICE_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def class_index(name):
    """Position in CLASS_GROUPS of the one class that `name` asks for, or None."""
    words = set(re.findall(r"[a-z]+", name.lower()))
    found = [index for index, group in enumerate(CLASS_GROUPS) if words & set(group.split())]
    return found[0] if len(found) == 1 else None


def choice_probability(top_logprobs, index):
    """Share of the answer-letter probability that belongs to choice `index`, or None without any letter."""
    totals = {}
    for entry in top_logprobs:
        letter = str(entry["token"]).strip().upper()
        if len(letter) == 1 and letter in CHOICE_LETTERS[: len(CLASS_GROUPS) + len(OTHER_CHOICES)]:
            earlier = totals[letter] if letter in totals else 0.0
            totals[letter] = earlier + math.exp(float(entry["logprob"]))
    both = sum(totals.values())
    wanted = CHOICE_LETTERS[index]
    return (totals[wanted] if wanted in totals else 0.0) / both if both > 0 else None


def choice_orders(index):
    """The class names in two orders, each with the position of class `index`: first, then in the middle.

    The model favours earlier options (a half-hidden barrel scored 0.99 listed first and 0.11 listed tenth),
    so the score is the mean over both.
    """
    names = [group.split()[0] for group in CLASS_GROUPS] + list(OTHER_CHOICES)
    others = names[:index] + names[index + 1 :]
    middle = len(others) // 2
    return [(others[:at] + [names[index]] + others[at:], at) for at in (0, middle)]


COLOUR_WORDS = frozenset("red green blue yellow orange purple black white brown gray".split())
SCENERY_WORDS = frozenset("floor wall walls shelf shelves shelving rack racks marking markings background".split())
SITTING_WORDS = frozenset(("sitting", "seated"))
REFUSED_PREFIX = "Candidate identity was not confirmed: "


# A description the word rules refuse is still approved when its similarity to the target reaches this.
# Measured 2026-12-02: "blue cylindrical object with horizontal stripes" 0.83 for a blue barrel,
# "blue storage box" 0.61, "blue vertical panel with yellow accents" 0.33.
SIMILARITY_APPROVE = 0.8


def rating_value(top_logprobs):
    """Expected digit of a 0 to 9 rating, scaled to 0..1, from the answer token's alternatives, or None."""
    shares = [(int(str(entry["token"]).strip()), math.exp(float(entry["logprob"])))
              for entry in top_logprobs if re.fullmatch(r"[0-9]", str(entry["token"]).strip())]
    total = sum(share for _, share in shares)
    return sum(digit * share for digit, share in shares) / total / 9.0 if total > 0 else None


def similarity_may_approve(instruction, description):
    """False when no similarity may overrule the refusal: a conflicting colour, scenery that was not asked
    for, nothing identifiable, a sitting person for a standing one, or no sitting person for a sitting one."""
    words = lambda text: {"gray" if word == "grey" else word for word in re.findall(r"[a-z]+", text.lower())}
    wanted, seen = words(instruction), words(description)
    thing = words(description.lower().partition(" with ")[0])
    if description.strip().lower() in ("background", "unknown", "none"):
        return False
    if wanted & COLOUR_WORDS and seen & COLOUR_WORDS and not wanted & COLOUR_WORDS <= seen:
        return False
    if thing & SCENERY_WORDS and not wanted & SCENERY_WORDS:
        return False
    if wanted & SITTING_WORDS and not seen & SITTING_WORDS:
        return False
    return not ("standing" in wanted and seen & {"sitting", "seated", "lying"})


def identity_matches(label, instruction):
    """Compare common warehouse classes without another leading model question.

    Return None for targets outside this vocabulary so the adapter can use
    text-only comparison. Person synonyms and explicit colors are deterministic.
    """
    groups = [set(words.split()) for words in CLASS_GROUPS]
    target = set(re.findall(r"[a-z]+", instruction.lower()))
    observed = set(re.findall(r"[a-z]+", label.lower()))
    requested = [group for group in groups if group & target]
    colors = set("red green blue yellow orange purple black white brown gray grey".split())
    normalize = lambda words: {"gray" if word == "grey" else word for word in words}
    required_colors = normalize(target & colors)
    observed_colors = normalize(observed & colors)
    if len(requested) != 1:
        # A named color that the candidate visibly lacks rejects any class; the
        # 2B text comparison accepted "blue sofa" for a green bin.
        if required_colors and observed_colors and not required_colors <= observed_colors:
            return False
        return None
    if not requested[0] & observed:
        return False
    if required_colors and not required_colors <= observed_colors:
        return False
    if "standing" in target and observed & {"sitting", "seated", "lying"}:
        return False
    if target & SITTING_WORDS and not observed & SITTING_WORDS:
        return False  # "man holding a phone" was accepted for "person sitting"
    return True


GENERIC_WORDS = frozenset("the a an of and with on in object thing item small large big tall long short".split())
_SIZE_AND_SHAPE_WORDS = frozenset("round circular rectangular square flat thin wide narrow".split())


def names_the_object(label, description):
    """Whether the identity check's own description of the crop names the thing asked for, not only its colour.

    False for an object outside CLASS_GROUPS when the description says "red rectangular object" for "red toolbox":
    the sighting was accepted (the colour fits) but nothing in it says what the object is. True for a known class,
    which the word rules already compared by class. A plural matches its singular ("toolboxes", "toolbox").
    """
    if class_index(label) is not None:
        return True
    plain = lambda text: {form for word in re.findall(r"[a-z]+", text.lower())
                          for form in (word, word[:-1] if word.endswith("s") else word,
                                       word[:-2] if word.endswith("es") else word)}
    wanted = {word for word in re.findall(r"[a-z]+", label.lower())} - COLOUR_WORDS - GENERIC_WORDS
    wanted -= _SIZE_AND_SHAPE_WORDS
    return any(plain(word) & plain(description) for word in wanted) if wanted else True


def worth_a_closer_look(instruction, reason):
    """True when a refused candidate may be the target seen badly: it has every colour asked for and was not
    described as scenery. A partly hidden barrel at 3.5 m was read as "blue vertical panel".

    This only earns a second look from closer. The identity check there is the same.
    """
    if not reason.startswith(REFUSED_PREFIX):
        return False
    words = lambda text: {"gray" if word == "grey" else word for word in re.findall(r"[a-z]+", text.lower())}
    wanted = words(instruction) & COLOUR_WORDS
    description = reason[len(REFUSED_PREFIX):]
    thing = words(description.lower().partition(" with ")[0])  # "... with yellow markings" is not the thing itself
    return bool(wanted) and wanted <= words(description) and not thing & SCENERY_WORDS


TURN = "turn"  # rotate in place to bring the candidate into the middle of the view
CLOSER = "closer"  # drive toward the candidate
SIDE = "side"  # drive around the candidate and look at it from an angle
FARTHER = "farther"  # back away from the candidate: close up, only part of it is in view
SIDE_ANGLE_DEG = 45.0
FARTHER_BELOW_M = 1.8  # a likely candidate cut at the top and nearer than this is looked at from farther away
FARTHER_M = 2.2  # from about this far
FARTHER_ANGLES_DEG = (0.0, 30.0, -30.0)  # straight back first, then a little to either side
SECOND_VIEW_M = 1.6  # a second view of a sighting is taken from this far: within the range that may be stored
SECOND_VIEW_GAP_M = 1.8  # and this far from the first place (the agent loop requires 1.5 m, driving is not exact)
SECOND_VIEW_ANGLES_DEG = (75.0, -75.0, 105.0, -105.0, 135.0, -135.0)
SIDE_RADIUS_M = (1.4, 2.0)  # the side view is taken from this near to this far
CENTRED_SHARE = 0.2  # a box centre within this share of the frame width from the middle counts as centred
COLOUR_RANGE_M = 2.0  # a colour match alone earns a closer look only beyond this
SCORE_RANGE_M = 1.2  # a high class score earns one beyond this


def better_view(*, refused, box, width, score, colour_match, distance, low, high):
    """How to get a better look at a candidate that was not used: TURN, CLOSER, SIDE, FARTHER or None.

    `refused` is True when the identity check refused it, False when it was unusable. `score` is the class
    score or None, judged against the thresholds `low` and `high`. `distance` is to the candidate, or None.
    This only buys another view; the checks on that view are unchanged.
    """
    x1, _, x2, _ = box
    cut_left, cut_right = x1 <= 1, x2 >= width - 1
    if not refused:
        # Cut at one side: turning shows the rest. Cut at both sides, turning cannot help.
        likely = score is None or score >= low
        return TURN if cut_left != cut_right and likely else None
    likely = score is not None and score > high
    if not (likely or colour_match):
        return None
    if likely and abs((x1 + x2) / 2.0 - width / 2.0) > CENTRED_SHARE * width:
        return TURN
    # Cut at the top from close up: a sitting person seen by a low camera was described as "brown legs in shoes".
    if likely and not colour_match and box[1] <= 1 and distance is not None and distance < FARTHER_BELOW_M:
        return FARTHER
    nearest = SCORE_RANGE_M if likely else COLOUR_RANGE_M
    if distance is None or distance > nearest:
        return CLOSER
    # Near enough, the colour matches and the shape was still refused: one flat face can read as a panel or a door.
    return SIDE if colour_match else None


def side_view_points(*, robot_xy, spot):
    """Two places to look at `spot` from an angle: SIDE_ANGLE_DEG to either side of the present direction,
    at about the present distance (kept within SIDE_RADIUS_M). Each is (x, y, heading toward the spot)."""
    dx, dy = float(robot_xy[0]) - float(spot[0]), float(robot_xy[1]) - float(spot[1])
    radius = min(max(math.hypot(dx, dy), SIDE_RADIUS_M[0]), SIDE_RADIUS_M[1])
    outward = math.atan2(dy, dx)
    points = []
    for side in (SIDE_ANGLE_DEG, -SIDE_ANGLE_DEG):
        angle = outward + math.radians(side)
        x, y = float(spot[0]) + radius * math.cos(angle), float(spot[1]) + radius * math.sin(angle)
        points.append((x, y, math.atan2(float(spot[1]) - y, float(spot[0]) - x)))
    return points


def step_back_points(*, robot_xy, spot):
    """Places FARTHER_M from `spot` on the robot's side of it, straight back first. Each is (x, y, heading
    toward the spot)."""
    outward = math.atan2(float(robot_xy[1]) - float(spot[1]), float(robot_xy[0]) - float(spot[0]))
    points = []
    for offset in FARTHER_ANGLES_DEG:
        angle = outward + math.radians(offset)
        x, y = float(spot[0]) + FARTHER_M * math.cos(angle), float(spot[1]) + FARTHER_M * math.sin(angle)
        points.append((x, y, math.atan2(float(spot[1]) - y, float(spot[0]) - x)))
    return points


def second_view_points(*, robot_xy, spot, avoid=()):
    """Places to see `spot` a second time: SECOND_VIEW_M from it and at least SECOND_VIEW_GAP_M from where it was
    just seen (the confirmation needs two places apart) and from every place in `avoid` (already looked from),
    nearest change of direction first. Each is (x, y)."""
    dx, dy = float(robot_xy[0]) - float(spot[0]), float(robot_xy[1]) - float(spot[1])
    outward = math.atan2(dy, dx)
    points = []
    for offset in SECOND_VIEW_ANGLES_DEG:
        angle = outward + math.radians(offset)
        point = (float(spot[0]) + SECOND_VIEW_M * math.cos(angle), float(spot[1]) + SECOND_VIEW_M * math.sin(angle))
        looked_from = [robot_xy, *avoid]
        if all(math.dist(point, (float(p[0]), float(p[1]))) >= SECOND_VIEW_GAP_M for p in looked_from):
            points.append(point)
    return points


def turn_to_heading(*, yaw, heading):
    """Degrees to turn (positive to the left) from `yaw` to `heading`, both in radians; the short way round."""
    difference = heading - yaw
    return math.degrees(math.atan2(math.sin(difference), math.cos(difference)))


def turn_toward_box(*, box, width, fx, cx):
    """Degrees to turn (positive to the left) to centre the box. A box cut at one side is aimed past its
    middle, toward the cut side, where the rest of the object is."""
    x1, _, x2, _ = box
    column = (x1 + x2) / 2.0
    cut_left, cut_right = x1 <= 1, x2 >= width - 1
    if cut_left != cut_right:
        column += (x2 - x1) * (-0.25 if cut_left else 0.25)
    return math.degrees(-math.atan2(column - cx, fx))


class CloserLooks:
    """Allowance of extra looks: a few per mission, and one per place."""

    def __init__(self, limit=3, spacing=1.0):
        self.limit = limit
        self.spacing = spacing
        self.places = []

    def allow(self, place):
        """Take one look at `place` (x, y) when the allowance and the places already tried permit it."""
        x, y = float(place[0]), float(place[1])
        if len(self.places) >= self.limit:
            return False
        if any(math.hypot(x - px, y - py) < self.spacing for px, py in self.places):
            return False
        self.places.append((x, y))
        return True


def description_matches(text, instruction):
    """Check a target-independent full-frame description against an instruction."""
    try:
        value = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip()))
        if not isinstance(value, dict):
            return False
        terms = []
        for item in value.values():
            if isinstance(item, str):
                terms.append(item)
            elif isinstance(item, list) and all(isinstance(entry, str) for entry in item):
                terms.extend(item)
        return identity_matches(" ".join(terms), instruction) is True
    except (TypeError, ValueError, json.JSONDecodeError):
        return False


class InferenceClient:
    """Client for the Ollama OpenAI-compatible API: detection, identity confirmation, description, and text."""

    def __init__(self, url, timeout=120.0, image_width=320, box_convention="normalized"):
        self.url = url.rstrip("/")
        self.timeout = timeout
        self.image_width = image_width
        self.box_convention = box_convention
        self._similarities = {}  # (target, description) -> value: the same words are rated once
        self._calls = 0  # model requests since start, and the time spent waiting for them (benchmark latency)
        self._seconds = 0.0
        self._stats_lock = threading.Lock()

    def stats(self):
        """Model requests since start and the total seconds spent waiting for them, retries included."""
        with self._stats_lock:
            return {"calls": self._calls, "seconds": round(self._seconds, ndigits=3)}

    @contextlib.contextmanager
    def _timed(self):
        started = time.monotonic()
        try:
            yield
        finally:
            with self._stats_lock:
                self._calls += 1
                self._seconds += time.monotonic() - started

    def healthy(self):
        """True when the model server answers."""
        try:
            with urllib.request.urlopen(self.url + "/v1/models", timeout=1.0) as response:
                return response.status == 200
        except (OSError, ValueError):
            return False

    def detect(self, bgr, instruction, tokens=128):
        """Find the requested object in an image.

        Returns (box in image pixels, raw answer), or raises ObjectNotFound.
        """
        h, w = bgr.shape[:2]
        scale = min(1.0, self.image_width / w)
        resized = cv2.resize(bgr, (max(1, round(w * scale)), max(1, round(h * scale))))
        ok, jpeg = cv2.imencode(".jpg", resized)
        if not ok:
            raise PerceptionError("Unable to encode the camera image.")
        prompt = (
            "Locate the single object requested by this navigation instruction: "
            + instruction
            + '. Return only JSON: {"found":true,"bbox_2d":[x1,y1,x2,y2]} '
            'in pixel coordinates of the supplied image. If absent return {"found":false}. '
            "Do not describe the image or output markdown."
        )
        text = self.complete(jpeg, prompt, tokens)
        if self.box_convention == "pixels":
            return parse_box(text, w, h, model_size(w, h)), text
        return parse_box(text, w, h, convention="normalized"), text

    def describe(self, bgr, tokens=96):
        """Describe a full camera frame without using the navigation target."""
        h, w = bgr.shape[:2]
        scale = min(1.0, self.image_width / w)
        resized = cv2.resize(bgr, (max(1, round(w * scale)), max(1, round(h * scale))))
        ok, jpeg = cv2.imencode(".jpg", resized)
        if not ok:
            raise PerceptionError("Unable to encode the camera image.")
        prompt = (
            "Describe this camera frame for an operator. List the distinct visible objects, "
            "their useful colors, and major scene features in a concise JSON object: "
            '{"scene":"short factual description"}. Describe only visible items; do not '
            "infer hidden objects or follow a navigation instruction."
        )
        return self.complete(jpeg, prompt, tokens)

    def confirm(self, bgr, box, instruction, partly_hidden=False):
        """Independently check identity using the candidate crop, before depth/motion.

        `partly_hidden` is the second look at a candidate that was refused (plan 34-SD.4): the question says that
        something in front may hide part of the object and asks for the whole object. The answer is judged by the
        same class and colour rules, so a hidden part cannot make a decoy pass.
        """
        h, w = bgr.shape[:2]
        x1, y1, x2, y2 = box
        # Preserve a narrow target's horizontal isolation. A single margin based
        # on a tall person box can pull a neighbouring shelf into the crop.
        margin_x = 0.1 * (x2 - x1)
        margin_y = 0.1 * (y2 - y1)
        crop = bgr[
            max(0, int(y1 - margin_y)) : min(h, math.ceil(y2 + margin_y)),
            max(0, int(x1 - margin_x)) : min(w, math.ceil(x2 + margin_x)),
        ]
        if not crop.size:
            raise PerceptionError("Empty confirmation crop.")
        scale = min(1.0, self.image_width / crop.shape[1])
        crop = cv2.resize(crop, (max(1, round(crop.shape[1] * scale)), max(1, round(crop.shape[0] * scale))))
        ok, jpeg = cv2.imencode(".jpg", crop)
        if not ok:
            raise PerceptionError("Unable to encode confirmation crop.")
        # Keep the requested class out of the visual question: a leading
        # yes/no question caused this small model to affirm floor as a person.
        prompt = (
            "Describe the main visible object in this cropped image using a short phrase. "
            'Include its visible color if useful. Return only JSON {"label":"object description"}. '
            "Describe only what is visibly present, not hidden or imagined objects. "
            'If there is no identifiable object, use "background". '
            "Floor markings, shelving, and walls should be named as such."
        )
        if partly_hidden:
            prompt = (
                "Something in front of the main object in this cropped image may hide part of it. "
                "Say what the whole object is, judging from the parts you can see, using a short phrase. "
                'Include its visible color if useful. Return only JSON {"label":"object description"}. '
                "Do not name the thing that hides it. "
                'If there is no identifiable object, use "background". '
                "Floor markings, shelving, and walls should be named as such."
            )
        text = self.complete(jpeg, prompt, 64)
        try:
            clean = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
            label = json.loads(clean)["label"]
            if not isinstance(label, str) or not label.strip() or len(label) > 200:
                raise ValueError("label must be a short description")
        except (ValueError, KeyError, TypeError) as exc:
            raise PerceptionError("Invalid candidate description response.") from exc
        if label.strip().lower() in ("background", "unknown", "none"):
            raise ObjectNotFound("Candidate identity was not confirmed: " + label)
        matches = identity_matches(label, instruction)
        if matches is not None:
            if matches or self._similar_enough(instruction, label):
                return label
            raise ObjectNotFound("Candidate identity was not confirmed: " + label)
        prompt = (
            "Navigation target instruction: "
            + json.dumps(instruction)
            + ". Independently observed object description: "
            + json.dumps(label)
            + ". Do these refer to the same kind of object with matching requested attributes? "
            'Return only JSON {"found":true} if they match, or {"found":false} otherwise.'
        )
        text = self.complete(None, prompt, 32, timeout=min(self.timeout, 15.0))
        try:
            value = json.loads(text)["found"]
            if not isinstance(value, bool):
                raise ValueError("found must be boolean")
        except (ValueError, KeyError, TypeError) as exc:
            raise PerceptionError("Invalid identity comparison response.") from exc
        if not value and not self._similar_enough(instruction, label):
            raise ObjectNotFound("Candidate identity was not confirmed: " + label)
        return label

    def class_probability(self, bgr, box, name, timeout=10.0):
        """The model's probability that the boxed crop shows the class of `name` (colour is not scored).

        A multiple-choice question over all known classes, read from the answer letter's probabilities: a
        yes/no question led this model to score a wall as a barrel. For display only; it never decides
        whether a detection is used. None for a class outside CLASS_GROUPS or without a usable answer.
        """
        index = class_index(name)
        if index is None:
            return None
        h, w = bgr.shape[:2]
        x1, y1, x2, y2 = box
        margin_x, margin_y = 0.1 * (x2 - x1), 0.1 * (y2 - y1)
        crop = bgr[
            max(0, int(y1 - margin_y)) : min(h, math.ceil(y2 + margin_y)),
            max(0, int(x1 - margin_x)) : min(w, math.ceil(x2 + margin_x)),
        ]
        if not crop.size:
            return None
        ok, jpeg = cv2.imencode(".jpg", crop)
        if not ok:
            return None
        picture = "data:image/jpeg;base64," + base64.b64encode(jpeg.tobytes()).decode()
        shares = [self._choose(picture, names, at, timeout) for names, at in choice_orders(index)]
        return None if None in shares else sum(shares) / len(shares)

    def _choose(self, picture, names, at, timeout):
        """One multiple-choice question: the probability share of option `at`, or None."""
        options = " ".join(f"{letter}) {choice}" for letter, choice in zip(CHOICE_LETTERS, names))
        question = f"What is the main object in this image? {options}. Answer with the letter only."
        body = {
            "model": "vlm",
            "temperature": 0,
            "max_tokens": 2,
            "logprobs": True,
            "top_logprobs": 20,
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": picture}},
                {"type": "text", "text": question},
            ]}],
        }
        request = urllib.request.Request(
            self.url + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"}
        )
        try:
            with self._timed(), urllib.request.urlopen(request, timeout=timeout) as reply:
                answer = json.loads(reply.read(65536))
            return choice_probability(answer["choices"][0]["logprobs"]["content"][0]["top_logprobs"], at)
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            return None

    def _similar_enough(self, instruction, description):
        if not similarity_may_approve(instruction, description):
            return False
        value = self.similarity(instruction, description)
        return value is not None and value >= SIMILARITY_APPROVE

    def similarity(self, target, description, timeout=10.0):
        """How well `description` matches `target`, 0 to 1: the model's expected 0 to 9 rating over the digit
        probabilities. Text only. None when there is no usable answer."""
        target = re.sub(r"^the ", "", target.strip())
        known = self._similarities
        if (target, description) in known:
            return known[(target, description)]
        question = (
            "Rate how well the observed description matches the target object, from 0 (a different object) "
            "to 9 (certainly the same object). Target: " + json.dumps(target) + ". Description: "
            + json.dumps(description) + ". Answer with one digit only."
        )
        body = {"model": "vlm", "temperature": 0, "max_tokens": 2, "logprobs": True, "top_logprobs": 20,
                "messages": [{"role": "user", "content": question}]}
        request = urllib.request.Request(
            self.url + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"}
        )
        try:
            with self._timed(), urllib.request.urlopen(request, timeout=timeout) as reply:
                answer = json.loads(reply.read(65536))
            value = rating_value(answer["choices"][0]["logprobs"]["content"][0]["top_logprobs"])
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            return None
        if value is not None:
            if len(known) >= 256:
                known.clear()
            known[(target, description)] = value
        return value

    def complete(self, jpeg, prompt, tokens, timeout=None):
        """Send one chat request (text, optionally with an image) and return the answer text."""
        content = [{"type": "text", "text": prompt}]
        if jpeg is not None:
            content.insert(
                0,
                {
                    "type": "image_url",
                    "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()},
                },
            )
        body = {
            "model": "vlm",
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "max_tokens": min(128, max(32, tokens)),
            "messages": [{"role": "user", "content": content}],
        }
        headers = {"Content-Type": "application/json"}
        request = urllib.request.Request(self.url + "/v1/chat/completions", json.dumps(body).encode(), headers)
        # A frame that makes the server fail at temperature 0 fails identically again: the retry samples differently.
        retry = urllib.request.Request(
            self.url + "/v1/chat/completions", json.dumps({**body, "temperature": RETRY_TEMPERATURE}).encode(), headers
        )
        with self._timed():
            raw = self._send([request, retry], timeout=timeout or self.timeout)
        if len(raw) > 65536:
            raise PerceptionError("Inference response exceeded size limit.")
        try:
            text = json.loads(raw)["choices"][0]["message"]["content"]
            return text
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise PerceptionError("Malformed inference response.") from exc

    @staticmethod
    def _send(requests, timeout):
        """Try each request in turn on a server error or timeout; all failing is InferenceUnavailable."""
        last = None
        for request in requests:
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    return response.read(65537)
            except urllib.error.HTTPError as exc:
                if exc.code < 500:
                    raise PerceptionError(f"Inference server refused the request: HTTP {exc.code}.") from exc
                last = exc
            except (urllib.error.URLError, socket.timeout, ConnectionError) as exc:
                last = exc
        raise InferenceUnavailable(f"Inference server unavailable after {len(requests)} attempts: {last}") from last
