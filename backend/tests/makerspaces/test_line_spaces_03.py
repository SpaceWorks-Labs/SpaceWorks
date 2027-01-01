"""Regressions for makerspace cleanup, kiosk standing and membership admission."""

from datetime import timedelta
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.http import Http404
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.makerspaces import membership_services, storage_reservation_cleanup, subdomain_decisions, volunteer_hours
from apps.makerspaces.models import MembershipRequest, Station, VolunteerHourEntry
from apps.makerspaces.models_station_leases import StationOperatorLease
from apps.makerspaces.models_storage_reservations import StorageQuotaReservation
from apps.space_controls.models import SpaceControlState
from tests.account_split.sweep_g1_helpers import event_staff
from tests.events.checkin_helpers import client_for
from tests.makerspaces.l4_helpers import features_off, features_on
from tests.makerspaces.test_join_order_975 import apply, row_of, world
from tests.makerspaces.test_kiosk_stations import kiosk_settings, kiosk_space  # noqa: F401
from tests.makerspaces.test_membership_j1 import member_role, user
from tests.makerspaces.test_volunteer_credit_conditions_246 import _member, _ready
from tests.test_subdomain_approval import make_pending_request, make_superadmin

pytestmark = pytest.mark.django_db


def test_expired_unreleased_upload_precedes_reconciliation_receipts(monkeypatch, settings):
    settings.AWS_S3_ENDPOINT_URL = ""
    space = kiosk_space("reservation-sweep-order")
    now = timezone.now()

    def receipt(name, due, *, released):
        key = f"member/{space.pk}/{name}.png"
        return StorageQuotaReservation.objects.create(
            makerspace=space, object_key=key, final_key=key, staging_key=f"staging/{key}",
            bucket="private", final_bucket="public", size_bytes=1, kind="public_image",
            expires_at=due, released=released)

    receipt("previously-released", now - timedelta(hours=2), released=True)
    abandoned = receipt("abandoned", now - timedelta(hours=1), released=False)
    processed = []

    def cleanup(pk, *, held=None, **_more):
        processed.append(pk)
        return True

    monkeypatch.setattr(storage_reservation_cleanup, "cleanup", cleanup)
    assert storage_reservation_cleanup.sweep(limit=1) == 1
    assert processed == [abandoned.pk]


def test_outdated_storage_identity_does_not_block_healthy_reservations(monkeypatch, settings):
    settings.AWS_S3_ENDPOINT_URL = "https://current.example.test"
    space = kiosk_space("reservation-endpoint")
    now = timezone.now()
    for n, endpoint in enumerate(["https://old.example.test"] * 3 + [settings.AWS_S3_ENDPOINT_URL]):
        key = f"member/{space.pk}/image-{n}.png"
        receipt = StorageQuotaReservation.objects.create(
            makerspace=space, object_key=key, final_key=key, staging_key=f"staging/{key}",
            bucket="private", final_bucket="public", size_bytes=1, kind="public_image",
            expires_at=now - timedelta(hours=5 - n), storage_endpoint=endpoint)
    processed = []

    def cleanup(pk, *, held=None, **_more):
        processed.append(pk)
        return True

    monkeypatch.setattr(storage_reservation_cleanup, "cleanup", cleanup)
    assert storage_reservation_cleanup.sweep(limit=2) == 1
    assert processed == [receipt.pk]
    assert StorageQuotaReservation.objects.filter(makerspace=space).count() == 4


@pytest.mark.parametrize("method", ["get", "post"])
def test_station_list_and_create_conceal_foreign_kiosk_configuration(method):
    home = kiosk_space("kiosk-local")
    on = kiosk_space("kiosk-foreign-enabled")
    off = kiosk_space("kiosk-foreign-disabled")
    off.enabled_features = [feature for feature in off.enabled_features if feature != "inventory.kiosk"]
    off.save(update_fields=["enabled_features"])
    from apps.makerspaces.station_views_admin import _managed_makerspace

    actor = event_staff(home)
    with pytest.raises(Http404):
        _managed_makerspace(actor, on.pk)
    with pytest.raises(Http404):
        _managed_makerspace(actor, off.pk)
    client = client_for(actor)
    call = getattr(client, method)

    def request(pk):
        url = reverse("admin-kiosk-station-list-create", kwargs={"makerspace_id": pk})
        return call(url) if method == "get" else call(url, {"name": "Front", "kind": "handover"}, format="json")

    missing = request(10**9)
    assert (missing.status_code, missing.data["code"]) == (404, "not_found")
    for space in (on, off):
        response = request(space.pk)
        assert (response.status_code, response.data) == (missing.status_code, missing.data)
    assert not Station.objects.filter(makerspace__in=(on, off)).exists()


def test_read_only_station_leases_expire_without_blocking_another_space(settings):
    from apps.makerspaces.station_lease_cleanup import purge_expired_operator_leases

    settings.KIOSK_OPERATOR_LEASE_RETENTION_SECONDS = 60
    home = kiosk_space("kiosk-read-only")
    other = kiosk_space("kiosk-second-tenant")
    now = timezone.now()
    SpaceControlState.objects.update_or_create(makerspace=home, defaults={"read_only_at": now, "read_only_source": "manual"})
    leases = []
    for space, count in ((home, 5), (other, 1)):
        station = Station.objects.create(makerspace=space, kind="handover", name="Front")
        actor = event_staff(space, username=f"lease-{space.slug}")
        leases.extend(StationOperatorLease(
            makerspace=space, station=station, actor=actor, station_session_id=uuid4(),
            station_version=1, issued_at=now - timedelta(hours=2), expires_at=now - timedelta(hours=1)
        ) for _ in range(count))
    StationOperatorLease.objects.bulk_create(leases)
    counts = purge_expired_operator_leases(now=now, tenant_limit=2)
    assert (counts["leases"], counts["skipped"]) == (6, 0)
    assert not StationOperatorLease.objects.filter(makerspace__in=(home, other)).exists()


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_subdomain_decision_rolls_back_when_its_audit_fails(settings, monkeypatch, decision):
    settings.PLATFORM_DOMAIN_SUFFIX = ".example.test"
    space, _, row = make_pending_request("audited-domain", "audited")
    root = make_superadmin("domain-root")
    domain_before = space.frontend_domain
    record = subdomain_decisions.audit.record

    def fail_decision(actor, action, **kwargs):
        if action.startswith("makerspace.subdomain_request_"):
            raise RuntimeError("audit is unavailable")
        return record(actor, action, **kwargs)

    monkeypatch.setattr(subdomain_decisions.audit, "record", fail_decision)
    with pytest.raises(RuntimeError, match="audit is unavailable"):
        getattr(subdomain_decisions, decision)(root, row)
    row.refresh_from_db()
    space.refresh_from_db()
    assert row.status == "pending"
    assert space.frontend_domain == domain_before


def test_join_form_reads_do_not_spend_the_submission_budget():
    cache.clear()
    space, reviewer, applicant, _ = world("request_first")
    apply(space, applicant)
    membership_services.approve_request(reviewer, row_of(space, applicant), member_role(space))
    url = reverse("member-admission-form", args=[space.pk])
    client = client_for(applicant)
    for _ in range(11):
        response = client.get(url)
        assert response.status_code == 200
    completed = client.put(url, {"application_answers": {"why": "Make things"}}, format="json")
    assert completed.status_code == 200


def test_same_ip_can_peek_at_a_membership_invite_without_using_it():
    from apps.makerspaces.membership_invite_links import create_link

    cache.clear()
    space, reviewer, _, _ = world("request_first")
    features_on(space, "admission_tools")
    link, code = create_link(reviewer, space)
    url = f"/api/v1/public/{space.slug}/membership-invites/{code}"
    client = APIClient()
    for _ in range(11):
        response = client.get(url, REMOTE_ADDR="192.0.2.3")
        assert (response.status_code, response.data["valid"]) == (200, True)
    link.refresh_from_db()
    assert link.uses == 0


@pytest.mark.parametrize("param", ["registration_id", "guest_pass_id"])
def test_join_prefill_refuses_a_non_ascii_digit_without_a_server_error(param):
    space = _ready("prefill-ascii")
    features_on(space, "join_funnel")
    applicant = user("prefill-applicant")
    MembershipRequest.objects.create(makerspace=space, user=applicant, kind="request", state="requested")
    response = client_for(applicant).get(
        reverse("member-join-prefill", args=[space.pk]), {param: "\u00b2"})
    assert (response.status_code, response.data["code"]) == (404, "source_not_found")


@pytest.mark.allow_unadmitted_write(reason="The test itself switches the feature off inside the request.")
def test_member_log_checks_feature_after_unlocked_view_gate(monkeypatch):
    space = _ready("volunteer-toggle")
    actor = _member(space, "volunteer-toggle-member")
    log_hours = volunteer_hours.log_hours

    def toggle(actor, opened_space, member, **kwargs):
        features_off(space, "volunteer_credit")
        return log_hours(actor, opened_space, member, **kwargs)

    monkeypatch.setattr(volunteer_hours, "log_hours", toggle)
    response = client_for(actor).post(reverse("member-volunteer-hours", args=[space.pk]),
                                     {"minutes": 20, "worked_on": timezone.localdate().isoformat()}, format="json")
    assert (response.status_code, response.data["code"]) == (404, "feature_disabled")
    assert not VolunteerHourEntry.objects.filter(makerspace=space).exists()
