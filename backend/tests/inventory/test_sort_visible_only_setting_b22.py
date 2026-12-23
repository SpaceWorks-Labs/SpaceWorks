"""backend-B22 F8: a deployment can turn on ordering by visible counts only."""
import runpy
from pathlib import Path

import pytest
from django.conf import settings


@pytest.mark.parametrize(("value", "expected"), [(None, False), ("True", True)])
def test_the_switch_is_read_from_the_environment(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("PUBLIC_INVENTORY_SORT_VISIBLE_ONLY", raising=False)
    else:
        monkeypatch.setenv("PUBLIC_INVENTORY_SORT_VISIBLE_ONLY", value)
    module = runpy.run_path(str(Path(settings.BASE_DIR) / "config" / "settings_storage.py"))
    assert module["PUBLIC_INVENTORY_SORT_VISIBLE_ONLY"] is expected
    assert hasattr(settings, "PUBLIC_INVENTORY_SORT_VISIBLE_ONLY")
