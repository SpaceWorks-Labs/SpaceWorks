"""The environment of an installer test: the test runner's own keys must never reach the script under test."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
KEYS = json.loads((ROOT / "deploy/contracts/continuity.json").read_text(encoding="utf-8"))["keys"]


def without_keys(**extra):
    return {**{name: value for name, value in os.environ.items() if name not in {*KEYS, "EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION"}}, **extra}
