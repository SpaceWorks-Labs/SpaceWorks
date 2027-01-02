"""backend-B01 F2: one certificate that cannot be made fails alone, with a reason staff can read."""
from uuid import uuid4

import pytest
from django.db import OperationalError
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.events import services_certificates
from apps.events.certificates.batches import enqueue, project, run_chunk
from apps.events.certificates.models import CertificateIssueBatchItem
from apps.events.contributions.models_roles import EventRoleAssignment
from tests.events.admitted_setup_r41_cx11a import admitted
from tests.events.checkin_helpers import make_event, make_member, make_space, make_staff, register

pytestmark = pytest.mark.django_db(transaction=True)


def _batch(monkeypatch, slug, fail):
    monkeypatch.setattr("apps.events.certificates.tasks.dispatch_batch", lambda batch_id: None)
    real = services_certificates.validate_certificate_layout

    def validate(row):
        if row.recipient_name == "Too Long":
            raise fail
        return real(row)

    monkeypatch.setattr(services_certificates, "validate_certificate_layout", validate)
    space = make_space(slug)
    event, actor = make_event(space), make_staff(space)
    for username, name in (("long", "Too Long"), ("short", "Ada")):
        register(event, make_member(space, username=username, display_name=name), status="attended")
    return enqueue(event.pk, actor=actor, operation_id=uuid4(), expected_version=event.version, subjects=[],
                   all_attended=True, confirmed_count=2, publish_event_details=True), actor


def _shown(batch, viewer):
    """What the batch page answers: its view admits the viewer before it reads any name."""
    with admitted(batch.event, viewer, command="services_capabilities.authority_read"):
        return project(batch, viewer=viewer)


def test_a_name_that_does_not_fit_fails_only_that_certificate(monkeypatch):
    batch, actor = _batch(monkeypatch, "b01-layout", ValidationError({"layout": "Text does not fit."}))
    batch = run_chunk(batch.pk)
    data = _shown(batch, actor)
    assert (batch.state, data["completed"]) == ("completed", 1)
    [failure] = data["failures"]
    assert (failure["name"], failure["error_code"]) == ("Too Long", "layout_does_not_fit")
    assert failure["reason"]


def test_a_restricted_recipient_or_one_without_hours_fails_alone(monkeypatch):
    """The issuer manages members, so they get the exact refusal: it fails the item too, on the first run."""
    monkeypatch.setattr("apps.events.certificates.tasks.dispatch_batch", lambda batch_id: None)
    space = make_space("p1-f10")
    event, actor = make_event(space), make_staff(space)
    people = [make_member(space, username=f"p1-f10-{index}", display_name=f"Host {index}") for index in range(3)]
    roles = [EventRoleAssignment.objects.create(event=event, makerspace=space, member=person, role=role, state="approved")
             for person, role in zip(people, ("co_organizer", "co_organizer", "volunteer"))]
    batch = enqueue(event.pk, actor=actor, operation_id=uuid4(), expected_version=event.version, subjects=[
        {"subject_kind": "role_assignment", "subject_id": role.pk, "kind": "organiser_thanks"} for role in roles[:2]],
        publish_event_details=False)
    # Queued while their hours were verified; the hours were withdrawn since.
    CertificateIssueBatchItem.objects.create(batch=batch, subject_kind="role_assignment", subject_id=roles[2].pk,
                                             kind="volunteer_thanks")
    User.objects.filter(pk=people[0].pk).update(access_status="restricted")
    batch = run_chunk(batch.pk)
    assert batch.state == "completed"
    assert list(batch.items.order_by("subject_id").values_list("state", "error_code")) == [
        ("failed", "certificate_ineligible"), ("completed", ""), ("failed", "certificate_ineligible")]


def test_a_batch_with_one_failure_tells_its_issuer_once_and_a_clean_one_nobody(monkeypatch, settings):
    from apps.integrations.models_contract import NotificationEnvelope
    from apps.integrations.notification_resolution import eligible
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    batch, actor = _batch(monkeypatch, "p1-f13", ValidationError({"layout": "Text does not fit."}))
    for _ in range(2):
        run_chunk(batch.pk)
    notice = NotificationEnvelope.objects.get(event="certificate_batch_incomplete")
    assert (notice.recipient_id, notice.source_id, notice.makerspace_id) == (actor.pk, str(batch.pk), batch.event.makerspace_id)
    assert "Too Long" not in notice.message_body and f"certificateBatch={batch.pk}" in notice.message_body
    with admitted(batch.event, actor, command="services_capabilities.authority_read"):
        assert eligible(notice)

    monkeypatch.undo()
    monkeypatch.setattr("apps.events.certificates.tasks.dispatch_batch", lambda batch_id: None)
    space = make_space("p1-f13-clean")
    event, issuer = make_event(space), make_staff(space, username="p1-f13-clean")
    register(event, make_member(space, username="p1-f13-ada", display_name="Ada"), status="attended")
    clean = enqueue(event.pk, actor=issuer, operation_id=uuid4(), expected_version=event.version, subjects=[],
                    all_attended=True, confirmed_count=1, publish_event_details=False)
    assert run_chunk(clean.pk).state == "completed"
    assert NotificationEnvelope.objects.filter(event="certificate_batch_incomplete").count() == 1


def test_a_database_error_still_rolls_the_chunk_back_for_a_retry(monkeypatch):
    batch, _actor = _batch(monkeypatch, "b01-transient", OperationalError("connection lost"))
    with pytest.raises(OperationalError):
        run_chunk(batch.pk)
    batch.refresh_from_db()
    assert batch.state == "queued"
    assert set(batch.items.values_list("state", flat=True)) == {"queued"}


def test_the_count_is_real_and_every_failure_is_reachable(monkeypatch):
    batch, actor = _batch(monkeypatch, "b01-many", ValidationError({"layout": "Text does not fit."}))
    CertificateIssueBatchItem.objects.bulk_create(CertificateIssueBatchItem(
        batch=batch, subject_kind="registration", subject_id=10_000 + index, kind="attendance",
        state="failed", error_code="certificate_ineligible") for index in range(101))
    first, second = project(batch, viewer=actor), project(batch, viewer=actor, failures_page=2)
    assert (first["failed"], len(first["failures"]), len(second["failures"])) == (101, 100, 1)


def test_a_superadmin_without_a_data_window_reads_masked_names(monkeypatch):
    batch, _actor = _batch(monkeypatch, "b01-mask", ValidationError({"layout": "Text does not fit."}))
    run_chunk(batch.pk)
    root = User.objects.create_superuser("b01-root", "b01-root@example.test", "pw-b01-root-123456")
    [failure] = _shown(batch, root)["failures"]
    assert failure["name"] != "Too Long" and failure["pii_masked"] is True
