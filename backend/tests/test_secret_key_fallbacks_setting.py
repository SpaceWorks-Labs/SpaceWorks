"""An old SECRET_KEY stays valid while the new one takes over (persona-fx-backup F11)."""
import pytest

from tests.test_cloud_settings_conditions import import_settings


@pytest.mark.parametrize("value, expected", [("", []), ("old,older", ["old", "older"])])
def test_the_old_keys_come_from_the_environment(value, expected):
    result = import_settings("import config.settings as s; print(s.SECRET_KEY_FALLBACKS)", SECRET_KEY_FALLBACKS=value)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == str(expected)
