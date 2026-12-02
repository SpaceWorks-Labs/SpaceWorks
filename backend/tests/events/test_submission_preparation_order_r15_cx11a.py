"""Submission standing and owning switches precede all independent key work."""
from uuid import uuid4

import pytest
from django.db import connection
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.encryption import preparation, services, tenant_preparation
from apps.encryption.cache import dek_cache
from apps.encryption.crypto import is_envelope
from apps.encryption.models import MakerspaceEncryptionKey
from apps.events.models import EventCommandReceipt, HackathonApplication, HackathonConfig
from apps.events.submissions import pii, workflow
from apps.events.submissions.boundary_runtime import ProgrammeBoundary
from apps.events.submissions.errors import SubmissionError
from apps.events.submissions.models_projects import HackathonSubmission
from apps.makerspaces.guards import SurfaceOff
from tests.encryption.conftest import enabled_encryption
from tests.events.checkin_helpers import make_event, make_member, register
from tests.events.programme.mentoring.helpers import led_team
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def no_custody(space):
    assert connection.get_autocommit() and not connection.in_atomic_block
    assert not preparation.active_preparation()
    assert pii._prepared.get() is None
    assert not tenant_preparation.holds_tenant_key(space.pk)


@pytest.fixture(params=[False, True], ids=["legacy-no-key", "encrypted-cold-cache"])
def submission_world(request, settings):
    settings.PII_ENCRYPTION_ENABLED = False
    space = live_space("submission-preparation", MODULE_KEYS)
    owner, outsider = make_member(space, username="owner"), make_member(space, username="outsider")
    event = make_event(space)
    HackathonConfig.objects.create(event=event, enabled=True, attendance_required=False)
    registration = register(event, owner)
    team = led_team(event, owner, "Submission owners")
    HackathonApplication.objects.filter(event=event, member=owner).update(
        state="confirmed", registration=registration)
    project = HackathonSubmission.objects.create(event=event, team=team, title="Retained project")
    # Authenticate before encryption is enabled: no fixture key custody crosses a request.
    clients = {(user.pk, native): member_client(user, native)
               for user in (owner, outsider) for native in (False, True)}
    with enabled_encryption():
        if request.param:
            with pii.prepare_documents(event.pk):
                project.form_answers = {}
                project.save(update_fields=["form_answers"])
            raw = HackathonSubmission.objects.filter(pk=project.pk).values_list("form_answers", flat=True).get()
            assert is_envelope(raw)
        assert MakerspaceEncryptionKey.objects.filter(makerspace=space).count() == int(request.param)
        dek_cache.clear()
        no_custody(space)
        yield space, event, owner, outsider, team, project, clients
        no_custody(space)
        dek_cache.clear()


def block_preparation(monkeypatch):
    calls = []

    def forbidden(*args, **kwargs):
        calls.append("preparation")
        raise AssertionError("Refused submission must not prepare keys")

    def unavailable(*args, **kwargs):
        calls.append("broker")
        raise TimeoutError("Key broker unavailable")

    monkeypatch.setattr(pii, "prepare_documents", forbidden)
    monkeypatch.setattr(preparation, "prepare_tenants", forbidden)
    monkeypatch.setattr(services, "configured_broker", unavailable)
    monkeypatch.setattr(services, "broker_for_backend", unavailable)
    return calls


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("operation", ["get", "save", "submit", "withdraw"])
@pytest.mark.parametrize("target", ["outsider", "missing_team"])
@pytest.mark.parametrize("key", [None, "events", "events.hackathons"])
def test_member_http_conceals_before_key_preparation(submission_world, monkeypatch, native, operation, target, key):
    space, event, owner, outsider, team, _, clients = submission_world
    actor = outsider if target == "outsider" else owner
    client = clients[actor.pk, native]
    args = {"makerspace_id": space.pk, "pk": event.pk,
            "team_id": team.pk if target == "outsider" else 2147483647}
    suffix = "submission" + ("-" + operation if operation in {"submit", "withdraw"} else "")
    url = reverse("events-programme-member-teams-" + suffix, kwargs=args)
    data = {"operation_id": str(uuid4()), "expected_version": 1}
    before = domain_snapshot()
    keys = list(MakerspaceEncryptionKey.objects.filter(makerspace=space).order_by("pk").values())
    audits, receipts = AuditLog.objects.count(), EventCommandReceipt.objects.count()
    calls = block_preparation(monkeypatch)
    switched = None
    for enabled in (True, False, True):
        if not enabled and key:
            switched = disable(space, key)
        elif enabled and switched:
            restore(space, *switched)
        no_custody(space)
        with no_writes(http=True):
            response = client.get(url) if operation == "get" else getattr(
                client, "patch" if operation == "save" else "post")(
                    url, data, format="json", HTTP_IDEMPOTENCY_KEY=data["operation_id"])
        assert response_pair(response) == (404, "not_found")
        assert calls == []
        assert list(MakerspaceEncryptionKey.objects.filter(makerspace=space).order_by("pk").values()) == keys
        assert AuditLog.objects.count() == audits
        assert EventCommandReceipt.objects.count() == receipts
        assert domain_snapshot() == before
        no_custody(space)


@pytest.mark.parametrize("key", ["events", "events.hackathons"])
@pytest.mark.parametrize("entry", ["team_boundary", "participant_boundary", "command"])
def test_direct_member_service_gates_before_preparation_then_restores(submission_world, monkeypatch, key, entry):
    space, event, owner, _, team, project, _ = submission_world
    operation = str(uuid4())

    def invoke():
        if entry == "command":
            return workflow.command(actor=owner, event_id=event.pk, team_id=team.pk, action="save",
                operation_id=operation, expected_version=1, data={"title": "Restored project"})
        with ProgrammeBoundary().locked(actor=owner, event_id=event.pk,
                team_id=None if entry == "participant_boundary" else team.pk, action="project_read") as context:
            return context

    before = domain_snapshot()
    switched = disable(space, key)
    with monkeypatch.context() as blocked:
        calls = block_preparation(blocked)
        no_custody(space)
        with no_writes(), pytest.raises((SurfaceOff, SubmissionError)) as caught:
            invoke()
        assert caught.value.status_code == 404
        assert str(caught.value.detail["code"]) == ("module_disabled" if key == "events" else "not_found")
        if key == "events":
            assert str(caught.value.detail["module"]) == "events"
        assert calls == []
        assert domain_snapshot() == before
        no_custody(space)
    restore(space, *switched)
    assert domain_snapshot() == before
    result = invoke()
    if entry == "command":
        project.refresh_from_db()
        assert (result["id"], result["version"], project.title, project.version) == (
            project.pk, 2, "Restored project", 2)
        receipt = EventCommandReceipt.objects.get(event=event, operation_uuid=operation)
        assert receipt.response_reference == result
        assert AuditLog.objects.filter(makerspace=space, action="event.submission_save", target_id=str(project.pk)).count() == 1
    else:
        assert (result.event.pk, result.member_ids) == (event.pk, (owner.pk,))
    assert MakerspaceEncryptionKey.objects.filter(makerspace=space).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="encryption.dek_created").count() == 1
    no_custody(space)
