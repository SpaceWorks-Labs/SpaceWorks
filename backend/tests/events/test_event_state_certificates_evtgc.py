"""EVT-GAP-C: certificate staff routes by event state (published, completed, cancelled), exact codes (decision 1172).

Planning, bulk enqueue, signatory edits and the verification policy never read `Event.status`. Issuing and reissuing do
(`issuance.create_for_subject_locked`: published or completed only), and revoke does not. A cancelled event therefore
takes a revoke, refuses a reissue with 409 `invalid_transition`, and a bulk batch on it fails each ITEM with
`certificate_ineligible` without crashing the worker.
"""
from uuid import uuid4

import pytest
from rest_framework.test import APIClient

from apps.events.certificates.batches import run_chunk
from apps.events.certificates.models import EventCertificatePublicationPolicy
from apps.events.models_certificates import EventAttendanceCertificate
from tests.events.checkin_helpers import make_event, make_member, make_space, make_staff, register
from tests.idcards_best.certs.helpers import ended_event, issue

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]
STATES = ["published", "completed", "cancelled"]


def _world(slug, status):
    if status == "completed":
        space, event = ended_event(slug)
    else:
        space = make_space(slug)
        event = make_event(space, status=status)
    space.enabled_features = [*space.enabled_features, "events.certificate_designer"]
    space.save(update_fields=("enabled_features",))
    staff = make_staff(space)
    attendee = make_member(space, "evtgc-attendee", display_name="Grace Hopper")
    registration = register(event, attendee, status="attended")
    client = APIClient()
    client.force_authenticate(staff)
    return space, event, staff, client, attendee, registration


@pytest.mark.parametrize("status", ["published", "completed"])
def test_signatory_save_policy_and_delete_apply_on_a_live_or_completed_event(status):
    space, event, _staff, client, attendee, _registration = _world(f"evtgc-sig-{status}", status)
    base = f"/api/v1/admin/events/{event.pk}/certificates/signatories/"
    saved = client.post(base, {"slot": 1, "name": "Dr Director", "title": "Director", "member_id": attendee.pk}, format="json")
    assert saved.status_code == 200, saved.data
    assert saved.data["signatories"][0]["member_name"] == "Grace Hopper"
    policy = client.post(base + "approval-policy/", {"required": True}, format="json")
    assert (policy.status_code, policy.data["approval_required"]) == (200, True), policy.data
    policy_off = client.post(base + "approval-policy/", {"required": False}, format="json")
    assert (policy_off.status_code, policy_off.data["approval_required"]) == (200, False), policy_off.data
    removed = client.delete(f"/api/v1/admin/events/{event.pk}/certificates/signatories/{1}/")
    assert removed.status_code == 200, removed.data
    assert client.get(base).data["signatories"] == []


def test_signatory_commands_are_refused_on_a_cancelled_event_and_write_nothing():
    """`services_certificate_templates._locked`: a cancelled event cannot change certificate designs."""
    space, event, _staff, client, attendee, _registration = _world("evtgc-sig-cancelled", "published")
    base = f"/api/v1/admin/events/{event.pk}/certificates/signatories/"
    assert client.post(base, {"slot": 1, "name": "Dr Director", "member_id": attendee.pk}, format="json").status_code == 200
    event.status = "cancelled"
    event.save(update_fields=["status"])
    pk = event.pk
    responses = (
        client.post(f"/api/v1/admin/events/{pk}/certificates/signatories/", {"slot": 2, "name": "Second", "member_id": attendee.pk}, format="json"),
        client.post(f"/api/v1/admin/events/{pk}/certificates/signatories/approval-policy/", {"required": True}, format="json"),
        client.delete(f"/api/v1/admin/events/{pk}/certificates/signatories/{1}/"),
    )
    for response in responses:
        assert (response.status_code, response.data["code"]) == (409, "invalid_transition"), response.data
    assert [row["slot"] for row in client.get(base).data["signatories"]] == [1]


@pytest.mark.parametrize("status", STATES)
def test_verification_policy_applies_in_every_event_state(status):
    space, event, _staff, client, _attendee, _registration = _world(f"evtgc-pol-{status}", status)
    event.refresh_from_db()
    response = client.post(f"/api/v1/admin/events/{event.pk}/certificates/verification-policy/",
                           {"operation_id": str(uuid4()), "expected_version": event.version, "enabled": True,
                            "certificate_ids": []}, format="json")
    assert response.status_code == 200, response.data
    assert EventCertificatePublicationPolicy.objects.get(event=event).enabled is True


def _plan_and_bulk(client, event):
    url = f"/api/v1/admin/events/{event.pk}/certificates/issue-plan/"
    plan = client.post(url, {"groups": ["attendance"]}, format="json")
    assert plan.status_code == 200, plan.data
    assert [row["name"] for row in plan.data["recipients"]] == ["Grace Hopper"]
    row = plan.data["recipients"][0]
    subject = {key: row[key] for key in ("subject_kind", "subject_id", "kind")}
    bulk = client.post(f"/api/v1/admin/events/{event.pk}/certificates/bulk/", {
        "operation_id": str(uuid4()), "expected_version": plan.data["event_version"], "subjects": [subject],
        "confirmed_count": 1, "publish_event_details": False}, format="json")
    assert bulk.status_code == 202, bulk.data
    return bulk.data["id"]


@pytest.mark.parametrize("status", ["published", "completed"])
def test_issue_plan_and_bulk_issue_a_certificate_on_a_live_or_completed_event(status):
    _space, event, _staff, client, _attendee, registration = _world(f"evtgc-bulk-{status}", status)
    batch_id = _plan_and_bulk(client, event)
    assert run_chunk(batch_id).state == "completed"
    cert = EventAttendanceCertificate.objects.get(event=event, registration=registration)
    assert (cert.kind, cert.revision) == ("attendance", 1)


def test_bulk_issue_on_a_cancelled_event_fails_the_item_and_not_the_worker():
    _space, event, _staff, client, _attendee, _registration = _world("evtgc-bulk-cancelled", "cancelled")
    batch_id = _plan_and_bulk(client, event)
    batch = run_chunk(batch_id)
    assert batch.state == "completed"
    items = list(batch.items.values_list("state", "error_code"))
    assert items == [("failed", "certificate_ineligible")]
    assert not EventAttendanceCertificate.objects.filter(event=event).exists()


@pytest.mark.parametrize("status", ["published", "completed"])
def test_revoke_then_reissue_apply_on_a_live_or_completed_event(status):
    _space, event, _staff, client, _attendee, registration = _world(f"evtgc-rev-{status}", status)
    cert = issue(event, "registration", registration.pk)
    base = f"/api/v1/admin/events/{event.pk}/certificates/{cert.pk}/"
    event.refresh_from_db()
    revoked = client.post(base + "revoke/", {"operation_id": str(uuid4()), "expected_version": event.version,
                                             "reason": "staff_revoked"}, format="json")
    assert revoked.status_code == 200, revoked.data
    cert.refresh_from_db()
    assert (cert.status, cert.revocation_reason) == ("revoked", "staff_revoked")
    event.refresh_from_db()
    reissued = client.post(base + "reissue/", {"operation_id": str(uuid4()), "expected_version": event.version},
                           format="json")
    assert reissued.status_code == 200, reissued.data
    fresh = EventAttendanceCertificate.objects.filter(event=event, registration=registration).exclude(status="revoked").get()
    assert fresh.revision == 2


def test_revoke_applies_but_reissue_is_refused_on_a_cancelled_event():
    _space, event, _staff, client, _attendee, registration = _world("evtgc-rev-cancelled", "published")
    cert = issue(event, "registration", registration.pk)
    event.status = "cancelled"
    event.save(update_fields=["status"])
    base = f"/api/v1/admin/events/{event.pk}/certificates/{cert.pk}/"
    event.refresh_from_db()
    revoked = client.post(base + "revoke/", {"operation_id": str(uuid4()), "expected_version": event.version,
                                             "reason": "event_cancelled"}, format="json")
    assert revoked.status_code == 200, revoked.data
    event.refresh_from_db()
    refused = client.post(base + "reissue/", {"operation_id": str(uuid4()), "expected_version": event.version},
                          format="json")
    assert (refused.status_code, refused.data["code"]) == (409, "invalid_transition"), refused.data
    assert EventAttendanceCertificate.objects.filter(event=event, registration=registration).count() == 1
