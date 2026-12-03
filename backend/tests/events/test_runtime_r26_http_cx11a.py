"""Fix pass 40 (CX11a R26 findings 3, 4, 5, 6) on real routes and services."""
import base64
import json
from contextlib import contextmanager
from datetime import timedelta
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.http import Http404
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.audit.models import AuditLog
from apps.encryption.events_admission import issue_grant, strict_scope
from apps.events import services_write_boundary
from apps.events.credentials import resolution
from apps.events.credentials.workflow import command, owner_payload
from apps.events.models import EventOrderSeat
from apps.events.models_attendance import EventCheckInEvent
from apps.makerspaces.guards import SurfaceOff
from tests.events.checkin_helpers import make_event, make_member, make_space, make_staff, register
from tests.events.preparation_helpers_r18_cx11a import cold_event_world, block_all_preparation  # noqa: F401
from tests.events.test_recipient_private_admission_r37_cx11a import addressed
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]
NEW = "new-attendee@example.test"


@pytest.mark.parametrize("operation", ["detail", "list", "assign", "chase"])
@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_private_order_projection_succeeds_after_its_committed_write(cold_event_world, operation, native):
    # R26-3: a successful order write (or plain read) never becomes a post-commit
    # internal error: the response is projected inside its own fresh read admission.
    world, seat, _, clients, _ = addressed(cold_event_world, "buyer_seat")
    recipient = cold_event_world[4]
    EventOrderSeat.objects.filter(pk=seat.pk).update(invited_at=timezone.now() - timedelta(days=2))
    kwargs = {"makerspace_id": world.space.pk, "order_id": seat.order_id}
    cache.clear()
    if operation == "detail":
        response = clients[native].get(reverse("member-order-detail", kwargs=kwargs))
    elif operation == "list":
        response = clients[native].get(reverse("member-orders", kwargs={"makerspace_id": world.space.pk}))
    elif operation == "assign":
        response = clients[native].post(reverse("member-order-attendees", kwargs=kwargs),
                                        {"assignments": {str(seat.pk): NEW}}, format="json")
    else:
        response = clients[native].post(reverse("member-order-chase", kwargs=kwargs), {}, format="json")
    assert response_pair(response) == (200, None), response.data
    order = response.data["results"][0] if operation == "list" else response.data
    if operation == "list":
        assert response.data["count"] == 1
    assert order["id"] == seat.order_id
    assert [(row["id"], row["attendee_email"]) for row in order["seats"]] == [
        (seat.pk, NEW if operation == "assign" else recipient.email)]
    invited = AuditLog.objects.filter(makerspace=world.space, action="event.seat_invited", target_id=seat.order_id)
    assert invited.count() == (1 if operation in ("assign", "chase") else 0)
    assert AuditLog.objects.filter(makerspace=world.space, action="event.order_attendees_updated").count() == (
        1 if operation == "assign" else 0)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_fence_violation_on_a_real_events_route_is_the_typed_internal_error(cold_event_world, monkeypatch, native):
    # R26-6: an intentionally unadmitted projection answers exactly 500 with the
    # canonical typed body, before any key, broker or write activity.
    world, seat, _, clients, _ = addressed(cold_event_world, "buyer_seat")

    @contextmanager
    def unadmitted(target, **kwargs):
        yield target
    url = reverse("member-order-detail", kwargs={"makerspace_id": world.space.pk, "order_id": seat.order_id})
    with monkeypatch.context() as scoped:
        attempts = block_all_preparation(scoped)
        scoped.setattr(services_write_boundary, "read_boundary", unadmitted)
        cache.clear()
        with no_writes(http=True):
            response = clients[native].get(url)
    assert response.status_code == 500
    assert json.loads(response.content) == {
        "detail": "Events private access requires matching live admission.", "code": "events_admission_required"}
    assert attempts == []
    cache.clear()
    assert response_pair(clients[native].get(url)) == (200, None)


@pytest.fixture
def credential_world(settings):
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"e" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"d" * 32).decode()
    space = make_space("r26-credential")
    event = make_event(space)
    operator, member = make_staff(space), make_member(space)
    registration = register(event, member)
    command(event.pk, registration.pk, actor=operator, operation_id=uuid4(),
            expected_version=event.version, action="rotate")
    registration.refresh_from_db()  # issuance switched it to credential_mode v2
    with strict_scope():  # Test seam: the owner's own admitted read of the payload.
        issue_grant(event_ids=(event.pk,), tenant_ids=(space.pk,), account_ids=(member.pk,),
                    subject=("test owner payload",), capabilities=("events",))
        payload = owner_payload(registration, actor=member)
    return space, event, operator, member, registration, payload


def spy_preparation(monkeypatch):
    calls = []
    real_digest, real_names = resolution.token_digest, resolution.registrations
    monkeypatch.setattr(resolution, "token_digest", lambda *a, **k: calls.append("digest") or real_digest(*a, **k))
    monkeypatch.setattr(resolution, "registrations", lambda *a, **k: calls.append("names") or real_names(*a, **k))
    return calls


@pytest.mark.parametrize("loss", ["no-standing", "module-off"])
def test_credential_confirm_admits_the_source_before_key_use_or_name_preparation(credential_world, monkeypatch, loss):
    # R26-4: standing and the live module admission precede the digest key and names.
    space, event, operator, member, registration, payload = credential_world
    actor = operator
    if loss == "no-standing":
        actor = make_member(space, username="no-check-in")
    else:
        space.enabled_modules = [value for value in space.enabled_modules if value != "events"]
        space.save(update_fields=["enabled_modules"])
    audits = AuditLog.objects.count()
    with monkeypatch.context() as scoped:
        calls = spy_preparation(scoped)
        # A plain member (no staff standing, decisions 593/733/1204) gets the bare Http404 a missing event raises.
        with pytest.raises((NotFound, Http404, PermissionDenied, SurfaceOff)) as caught:
            resolution.confirm(event.pk, payload, actor=actor, operation_id=uuid4(), credential_generation=1)
        assert calls == []
    if loss == "module-off":
        assert isinstance(caught.value, SurfaceOff) and caught.value.detail["code"] == "module_disabled"
        space.enabled_modules = [*space.enabled_modules, "events"]
        space.save(update_fields=["enabled_modules"])
    assert not EventCheckInEvent.objects.filter(registration=registration).exists()
    assert AuditLog.objects.count() == audits
    operation = uuid4()
    with monkeypatch.context() as scoped:
        calls = spy_preparation(scoped)
        result = resolution.confirm(event.pk, payload, actor=operator, operation_id=operation, credential_generation=1)
        assert calls[:2] == ["digest", "names"] and calls.count("names") == 1
    assert (result["status"], result["confirmable"], result["name"]) == ("attended", False, registration.name)
    replay = resolution.confirm(event.pk, payload, actor=operator, operation_id=operation, credential_generation=1)
    assert replay == result
    assert EventCheckInEvent.objects.filter(registration=registration).count() == 1


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_encrypted_cold_application_reloads_edits_and_submits(native, settings):
    # R26-5: the previous answers are read through the admitted mapped descriptor,
    # never json.loads(ciphertext). Create, reload, edit twice, then submit.
    from apps.encryption.cache import dek_cache
    from apps.encryption.crypto import is_envelope
    from apps.events.submissions import pii
    from tests.encryption.conftest import enabled_encryption
    from tests.events.route_helpers_cx11a_a3 import audit, command, model, personal, prepare_admission, send, staff_world
    from tests.events.test_submission_preparation_order_r15_cx11a import no_custody
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"e" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"d" * 32).decode()
    space, _, _, rows = staff_world(native)
    app, event, actor = prepare_admission(rows), rows["event"], rows["membership"].user
    snapshot = {"version": 2, "form_id": "application", "form_revision": 1, "answers": []}
    client = personal(rows, native)
    kwargs = {"makerspace_id": space.pk, "pk": event.pk}
    with enabled_encryption():
        with pii.prepare_documents(event.pk):
            app.answers_snapshot = json.dumps(snapshot)
            app.save(update_fields=["answers_snapshot"])
        raw = model("HackathonApplication").objects.filter(pk=app.pk).values_list("answers_snapshot", flat=True).get()
        assert is_envelope(raw)
        for step, version in (("patch", 1), ("patch", 2), ("submit", 3)):
            if step == "submit":
                app.registration = rows["registration"]
                app.save(update_fields=["registration"])
                rows["registration"].status = "pending_approval"
                rows["registration"].save(update_fields=["status"])
            dek_cache.clear()
            no_custody(space)
            body = command(version, event_date_revision=event.event_date_revision,
                form={"schema_version": 2, "form_id": "application", "revision": 1}, answers={},
                derivations={}, save_choices={}, saved_detail_versions={}, coc={"revision": 1, "accepted": True})
            response = send(client, "member-application-" + ("detail" if step == "patch" else "submit"), kwargs,
                            body, "patch" if step == "patch" else "post")
            assert response_pair(response) == (200, None), getattr(response, "data", response.content)
            app.refresh_from_db()
            assert (response.data["id"], app.version) == (app.pk, version + 1)
            assert json.loads(app.answers_snapshot) == snapshot
        assert app.state == "submitted"
        assert audit(rows, "event.hackathon.application_saved", app, actor).count() == 2
        assert audit(rows, "event.hackathon.application_submitted", app, actor).count() == 1
