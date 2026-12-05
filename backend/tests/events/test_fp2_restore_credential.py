import pytest
from django.urls import reverse
from rest_framework.exceptions import NotFound

from apps.audit.models import AuditLog
from apps.events.credentials.boundary import event_command
from apps.events.credentials.models import EventRegistrationCredential
from apps.events.credentials.preparation import prepared_issue
from apps.events.credentials.resolution import resolve
from apps.events.credentials.workflow import issue_locked
from apps.events.models_attendance import EventCheckInEvent
from tests.events.programme.credentials.test_credentials import check_in_admission, keys, member_payload  # noqa: F401
from tests.events.test_lane_b_restore import cancel, setup_restore
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def test_restored_registration_gets_a_new_usable_credential(keys):  # noqa: F811
    space, staff, event, owner, registration = setup_restore()
    with event_command(event.pk, actor=staff, permission="check_in", account_ids=(owner.pk,)) as (locked, actor):
        registration.event = locked
        old = issue_locked(locked, registration, actor=actor, prepared=prepared_issue(locked.pk, registration.pk))
    old_payload = member_payload(registration, owner)
    cancelled = cancel(registration, staff)
    old.refresh_from_db()
    assert old.revocation_reason == "cancelled" and old.revoked_at is not None

    response = authenticated_client(staff).post(
        reverse("admin-event-registration-restore", args=[cancelled.pk]), {}, format="json",
    )
    assert (response.status_code, response.json().get("code")) == (200, None)
    registration.refresh_from_db()
    assert registration.status == "registered"
    new = EventRegistrationCredential.objects.get(registration=registration, revoked_at__isnull=True)
    assert new.generation == old.generation + 1
    payload = member_payload(registration, owner)
    assert payload and payload != old_payload
    assert AuditLog.objects.filter(makerspace=space, action="event.credential_issued", meta__generation=new.generation).count() == 1

    before = AuditLog.objects.count()
    with check_in_admission(event, staff):
        with pytest.raises(NotFound) as failure:
            resolve(event, old_payload, actor=staff)
        assert (failure.value.status_code, failure.value.get_codes()) == (404, "not_found")
        found = resolve(event, payload, actor=staff)
    assert (found["registration_id"], found["credential_generation"], found["confirmable"]) == (
        registration.pk, new.generation, True,
    )
    assert not EventCheckInEvent.objects.filter(registration=registration).exists()
    assert AuditLog.objects.count() == before
