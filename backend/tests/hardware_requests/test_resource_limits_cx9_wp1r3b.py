"""Registry census for the three storage, monthly-request and kiosk quotas."""
import pytest

from apps.audit.models import AuditLog
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.managed_hosting.extra_quotas import ExtraQuotaReached
from apps.makerspaces import kiosk_station_services as kiosks
from apps.makerspaces.limit_registry import ENFORCEMENT
from apps.makerspaces.limits_uploads import STORAGE_CLASS_KEYS
from apps.makerspaces.models import Station
from tests.evidence import test_upload_transport_quotas_cx7_p4a as transport_matrix
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.makerspaces.test_kiosk_stations import kiosk_settings  # noqa: F401 - real credential fixture
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.operations.route_support_cx11b_g4 import snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_request_workflow,
              pytest.mark.area_lending, pytest.mark.area_guest_handover, pytest.mark.area_evidence_uploads]
STORAGE_KEYS = {"upload_bytes", "storage", STORAGE_CLASS_KEYS["evidence"]}
KEYS = {key for key, (path, _) in ENFORCEMENT.items()
        if path.startswith("hardware_requests/") or path == "makerspaces/kiosk_station_services.py"} | STORAGE_KEYS
ERRORS = {"upload_bytes": (400, "upload_limit"), "storage": (400, "limit_reached"),
          "storage_evidence_bytes": (409, "storage_evidence_bytes_quota_reached")}


def test_each_registered_resource_has_a_boundary_driver():
    assert KEYS == {"hardware_requests_monthly", "kiosk_stations", *ERRORS}
    assert STORAGE_KEYS == set(ERRORS)
    assert set(ERRORS) <= set(ENFORCEMENT)


@pytest.mark.parametrize("key", sorted(STORAGE_KEYS))
@pytest.mark.parametrize("transport", ["put", "post"])
def test_every_registered_evidence_budget_uses_the_real_shared_boundary_and_inert_replay(
        key, transport, settings):
    status, code = ERRORS[key]
    # The original CX7 driver asserts inclusive max, exact status/code, complete
    # unchanged photo/finalization/reservation/audit rows, and idempotent charging.
    transport_matrix.test_transport_max_next_refusal_and_replay_do_not_mutate_evidence(
        transport, key, status, code, settings)


@pytest.mark.parametrize("kind", kiosks.KIOSK_KINDS)
@pytest.mark.parametrize("limit", [0, 1])
def test_every_kiosk_creator_kind_enforces_zero_and_last_slot_without_losing_credentials(
        kind, limit, settings, monkeypatch):
    settings.MANAGED_PLANS_ENABLED = False
    space, _, actor, _, _, _ = handout_world(False, monkeypatch)
    space.resource_limit_overrides = {"kiosk_stations": limit}
    space.save(update_fields=["resource_limit_overrides"])
    if limit:
        audits = AuditLog.objects.count()
        station, credential, pin = kiosks.create_station(space, actor=actor, name="First", kind=kind)
        assert (station.makerspace_id, station.kind, credential.station_id, credential.version) == (space.pk, kind, station.pk, 1)
        assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["kiosk.station_created"]
        # Disabled stations still occupy their durable slot; disabling never
        # authorizes a second credential or silently discards historical custody.
        kiosks.disable(station, actor=actor)
    before = snapshot()
    with pytest.raises(ExtraQuotaReached) as failure:
        kiosks.create_station(space, actor=actor, name="Next", kind=kind)
    assert response_pair(workflow_exception_handler(failure.value, {})) == (409, "kiosk_stations_quota_reached")
    assert snapshot() == before
    assert Station.objects.filter(makerspace=space, kind__in=kiosks.KIOSK_KINDS).count() == limit
