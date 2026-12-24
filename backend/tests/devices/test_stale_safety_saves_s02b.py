"""A page left open never puts back a colleague's safety change (screens-02b-r3 F1)."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.devices import services_adapter_versions as versions
from apps.devices.models import AdapterBinding, AdapterTypeProfile
from apps.devices.serializers_adapter import BindingConfigSerializer, TypeProfileSerializer
from apps.devices.services_adapter_core import AdapterError
from apps.devices.views_adapter_push import _profile


def test_the_profile_check_compares_the_exact_time_and_an_absent_row(monkeypatch):
    now = timezone.now().replace(microsecond=123456)
    monkeypatch.setattr(versions, "lock_tenant", lambda pk: None)
    monkeypatch.setattr(versions, "get_profile", lambda *args: {"updated_at": now})
    # What the page got is what it sends back, to the microsecond.
    sent = TypeProfileSerializer(data={"expected_updated_at": _profile({"updated_at": now})["updated_at"]})
    assert sent.is_valid(), sent.errors
    versions.require_profile_unchanged(None, 1, 2, sent.validated_data["expected_updated_at"])
    for old in (None, now - timedelta(microseconds=1)):
        with pytest.raises(AdapterError) as refused:
            versions.require_profile_unchanged(None, 1, 2, old)
        assert (refused.value.status_code, refused.value.detail["code"]) == (409, "stale_version")
    assert _profile({"updated_at": None}) == {"updated_at": None}


def test_the_target_check_compares_the_overrides_it_read(monkeypatch):
    row = SimpleNamespace(makerspace_id=1, config={"require_area_clear": True}, refresh_from_db=lambda fields: None)
    monkeypatch.setattr(versions, "lock_tenant", lambda pk: None)
    monkeypatch.setattr(versions, "scoped_binding", lambda actor, pk: row)
    sent = BindingConfigSerializer(data={"max_on_seconds": 5, "expected_config": {"require_area_clear": True}})
    assert sent.is_valid(), sent.errors
    versions.require_config_unchanged(None, "b", sent.validated_data["expected_config"])
    with pytest.raises(AdapterError) as refused:
        versions.require_config_unchanged(None, "b", {})
    assert (refused.value.status_code, refused.value.detail["code"]) == (409, "stale_version")


@pytest.mark.django_db(transaction=True)
def test_a_profile_saved_from_an_old_page_is_refused_and_nothing_changes():
    from tests.parity_0120.adapter_api.adapter_case import adapter_case
    case = adapter_case("stale-profile")
    url = reverse("devices:admin-adapter-type-profile", args=[case["space"].pk, case["machine"].machine_type_id])
    put = lambda body: case["client"].put(url, body, format="json")  # noqa: E731
    page = case["client"].get(url).json()
    assert page["updated_at"] is None
    colleague = put({"require_area_clear": True, "expected_updated_at": None})
    assert colleague.status_code == 200, colleague.data
    saves = AuditLog.objects.filter(action="devices.adapter_profile_set").count()
    refused = put({"max_session_minutes": 60, "expected_updated_at": page["updated_at"]})
    assert refused.status_code == 409 and refused.json()["code"] == "stale_version"
    row = AdapterTypeProfile.objects.get(makerspace=case["space"])
    assert row.config == {"require_area_clear": True}
    assert AuditLog.objects.filter(action="devices.adapter_profile_set").count() == saves
    again = put({"require_area_clear": True, "max_session_minutes": 60, "expected_updated_at": colleague.json()["updated_at"]})
    assert again.status_code == 200 and "expected_updated_at" not in again.json()["config"]


@pytest.mark.django_db(transaction=True)
def test_a_target_saved_from_an_old_page_is_refused_and_nothing_changes():
    from tests.parity_0120.adapter_api.adapter_case import adapter_case
    case = adapter_case("stale-target")
    url = reverse("devices:admin-adapter-binding-config", args=[case["binding_id"]])
    put = lambda body: case["client"].put(url, body, format="json")  # noqa: E731
    assert put({"require_area_clear": True, "expected_config": {}}).status_code == 200
    refused = put({"auto_off_idle_minutes": 5, "expected_config": {}})
    assert refused.status_code == 409 and refused.json()["code"] == "stale_version"
    assert AdapterBinding.objects.get(pk=case["binding_id"]).config == {"require_area_clear": True}
    assert put({"require_area_clear": True, "auto_off_idle_minutes": 5, "expected_config": {"require_area_clear": True}}).status_code == 200
