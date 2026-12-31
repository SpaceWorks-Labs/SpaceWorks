"""backend-B09-r6 F4: a kept file that is not offered says why."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from apps.operations import serializers_report_schedules as serializers

NAMES = SimpleNamespace(key="r", identity_bearing=True, fields=())


@pytest.mark.parametrize("window,reach,reason", [(False, True, "window_needed"), (True, False, "built_with_other_access"),
                                                 (True, True, "")])
def test_the_delivery_says_why_there_is_no_link(window, reach, reason):
    delivery = SimpleNamespace(object_key="k", expires_at=None, created_at=datetime(2026, 1, 1, tzinfo=UTC),
                               schedule=SimpleNamespace(makerspace_id=4, report_key="r",
                                                        makerspace=SimpleNamespace(timezone="UTC")))
    serializer = serializers.ReportDeliverySerializer(context={"request": SimpleNamespace(user=object())})
    with patch.dict(serializers.REPORT_REGISTRY, {"r": NAMES}), \
            patch.object(serializers.pii_presentation, "pii_visible", return_value=window), \
            patch.object(serializers, "reach_matches", return_value=reach), \
            patch.object(serializers, "signed_download_url", return_value="link"):
        assert serializer.get_download_withheld(delivery) == reason
        assert serializer.get_download_url(delivery) == (None if reason else "link")
