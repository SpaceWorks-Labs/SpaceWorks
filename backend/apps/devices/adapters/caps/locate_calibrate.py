from ..capability import Capability
from ..schema import UUID, obj, text

# The adapter defines the coordinate names. The server bounds the pose to a flat map of scalars.
POSE = {
    "type": "object",
    "maxProperties": 20,
    "additionalProperties": {
        "type": ["string", "number", "boolean", "null"],
        "maxLength": 512,
        "minimum": -10**9,
        "maximum": 10**9,
    },
}
SECONDS = {"type": "integer", "minimum": 1, "maximum": 600}
CAPABILITY = Capability(
    "locate.calibrate", "Calibrate a pointer: jog/aim, stream position, save a pose per location, bin or item.",
    targets=("space", "storage_location", "item", "box"),  # a pointer is bound to the area it covers
    # The light may stay on for ``duration_seconds`` after a move. ``clear`` switches it off, for a target without
    # ``locate.indicate``.
    commands={"aim": obj({"pose": POSE, "duration_seconds": SECONDS}, ["pose"]),
              "jog": obj({"dx": {"type": "number"}, "dy": {"type": "number"}, "duration_seconds": SECONDS}),
              "clear": obj({})},
    events={"calibration.position": obj({"session_id": UUID, "pose": POSE}, ["session_id", "pose"])},
    routes=("POST calibration/{session_id}/position",),
)
CALIBRATION_HELLO = obj({"calibration_schema": {"type": "object"}})
SAVE = obj({"pose": POSE, "note": text(80)}, ["pose"])
