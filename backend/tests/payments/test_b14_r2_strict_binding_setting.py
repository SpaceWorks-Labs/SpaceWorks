"""B14 r2 F11 without a database: the strict refund matching switch is read from the environment."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("value, expected", [("true", "True"), (None, "False")])
def test_the_switch_reaches_the_setting(value, expected):
    env = {key: item for key, item in os.environ.items() if key != "PAYMENTS_STRICT_REFUND_WEBHOOK_BINDING"}
    if value is not None:
        env["PAYMENTS_STRICT_REFUND_WEBHOOK_BINDING"] = value
    code = "from config import settings_runtime as s; print(s.PAYMENTS_STRICT_REFUND_WEBHOOK_BINDING)"
    result = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True)
    assert result.stdout.strip().splitlines()[-1] == expected, result.stderr
