from datetime import datetime, timezone

import pytest

from apps.operations.platform_checks import backup_check, offsite_check


@pytest.mark.parametrize("check,data,key", [
    (backup_check, {"has_error": True, "status": "failed", "automatic_enabled": True}, "backup"),
    (offsite_check, [], "offsite"),
    (offsite_check, [{"name": "Offsite", "has_error": True, "state": "pending"}], "offsite"),
])
def test_deployment_backup_and_offsite_problems_link_to_platform_data(check, data, key):
    [problem] = check(data, datetime(2026, 12, 3, tzinfo=timezone.utc))
    assert problem["key"] == key
    assert problem["fix_url"] == "/admin/platform-data"
    assert problem["makerspace_id"] is None
