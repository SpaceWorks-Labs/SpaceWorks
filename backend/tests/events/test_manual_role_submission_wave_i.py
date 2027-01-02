"""Staff invitations without postings still use real owner/form/command gates."""
from uuid import uuid4

import pytest
from django.http import Http404

from apps.audit.models import AuditLog
from apps.events.contributions.management_workflow import save_role
from apps.events.contributions.models_roles import EventRoleAssignment
from apps.events.contributions.ports import install
from apps.events.contributions.role_workflow import edit
from apps.events.contributions.runtime import ContributorPorts
from apps.events.models import EventCommandReceipt
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.makerspaces.guards import SurfaceOff
from tests.events.collab_helpers import make_staff
from tests.events.organization_audience_helpers import local
from tests.events.ticketing_helpers import account, event_space, open_event

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def world(settings, role):
    settings.PII_ENCRYPTION_ENABLED = False
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    install(ContributorPorts())
    space = event_space("wave-i-roles")
    space.enabled_features += ["events.volunteering", "events.mentoring"]
    space.save(update_fields=["enabled_features"])
    event, owner = open_event(space), local(space, "wave-i-role-owner")
    manager = make_staff(space)
    row = save_role(actor=manager, event_id=event.pk, payload={"operation_id": uuid4(),
        "expected_version": 0, "member_id": owner.pk, "role": role}).row
    assert (row.posting_id, row.state, row.origin) == (None, "proposed", "staff")
    body = {"operation_id": uuid4(), "expected_version": row.version, "answers": {},
            "event_date_revision": event.event_date_revision}
    return space, event, owner, row, body


def snapshot():
    return {model._meta.label: list(model.objects.order_by("pk").values())
            for model in (EventRoleAssignment, EventCommandReceipt, AuditLog)}


@pytest.mark.parametrize("role", ["judge", "mentor", "volunteer"])
def test_invited_owner_submits_without_posting_and_replay_keeps_one_receipt(settings, role):
    _, event, owner, row, body = world(settings, role)
    first = edit(actor=owner, event_id=event.pk, assignment_id=row.pk, payload=body, submit=True)
    assert (first.status, first.replayed, first.row.pk, first.row.state) == (200, False, row.pk, "applied")
    assert first.row.submitted_at is not None
    assert EventCommandReceipt.objects.filter(event=event, actor=owner, operation_uuid=body["operation_id"]).count() == 1
    assert AuditLog.objects.filter(action="event.programme.role.submit", actor=owner, target_id=str(row.pk)).count() == 1
    before = snapshot()
    replay = edit(actor=owner, event_id=event.pk, assignment_id=row.pk, payload=body, submit=True)
    assert (replay.status, replay.replayed, replay.row.pk, replay.row.state) == (200, True, row.pk, "applied")
    assert snapshot() == before


@pytest.mark.parametrize("role,feature", [("judge", None), ("mentor", "events.mentoring"),
                                        ("volunteer", "events.volunteering")])
def test_manual_assignment_retains_owner_and_live_switch_refusals(settings, role, feature):
    space, event, owner, row, body = world(settings, role)
    peer = account("wave-i-role-peer")
    foreign = open_event(event_space("wave-i-foreign"))
    before = snapshot()
    for actor, event_id in ((peer, event.pk), (owner, foreign.pk)):
        with pytest.raises(Http404) as outsider:
            edit(actor=actor, event_id=event_id, assignment_id=row.pk, payload=body, submit=True)
        response = workflow_exception_handler(outsider.value, {})
        assert (response.status_code, response.data["code"]) == (404, "not_found")
        assert snapshot() == before
    modules, features = list(space.enabled_modules), list(space.enabled_features)
    for gate in (["events", feature] if feature else ["events"]):
        space.enabled_modules = [key for key in modules if key != gate]
        space.enabled_features = [key for key in features if key != gate]
        space.save(update_fields=["enabled_modules", "enabled_features"])
        with pytest.raises(SurfaceOff) as disabled:
            edit(actor=owner, event_id=event.pk, assignment_id=row.pk, payload=body, submit=True)
        assert (disabled.value.status_code, str(disabled.value.detail["code"])) == (
            404, "module_disabled" if gate == "events" else "feature_disabled")
        assert snapshot() == before
        space.enabled_modules, space.enabled_features = modules, features
        space.save(update_fields=["enabled_modules", "enabled_features"])
    restored = edit(actor=owner, event_id=event.pk, assignment_id=row.pk, payload=body, submit=True)
    assert (restored.status, restored.row.pk, restored.row.state) == (200, row.pk, "applied")


def test_manual_owner_is_reloaded_before_private_preparation(settings, monkeypatch):
    from apps.accounts.models import User
    from rest_framework.exceptions import PermissionDenied
    from apps.events.programme.role_forms import RoleForms
    _, event, owner, row, body = world(settings, "judge")
    stale = User.objects.get(pk=owner.pk)
    owner.access_status = "restricted"
    owner.save(update_fields=["access_status"])
    before = snapshot()
    monkeypatch.setattr(RoleForms, "prepare", lambda *a, **kw: pytest.fail("private preparation after restriction"))
    with pytest.raises(PermissionDenied) as restricted:
        edit(actor=stale, event_id=event.pk, assignment_id=row.pk, payload=body, submit=True)
    response = workflow_exception_handler(restricted.value, {})
    assert (response.status_code, response.data["code"]) == (403, "permission_denied")
    assert snapshot() == before
