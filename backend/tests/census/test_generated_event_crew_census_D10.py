"""Crew lifecycle and rejoin: real free places, exact refusal bodies and audits."""
import pytest

from apps.audit.models import AuditLog
from apps.events.contributions import crew_workflow as service
from apps.events.contributions.models_crew import EventCrewMember
from apps.events.hackathons.admission_errors import ProgrammeError
from apps.events.hackathons.admission_models import HackathonConfig
from apps.events.models import EventRegistration
from apps.events.models_participation import EventParticipationSettings
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.integrations.models_contract import NotificationEnvelope
from apps.payments.models import Payment
from tests.census.event_support_census_D10 import actions_since, assert_other_models_unchanged, world
from tests.census.generated_events_census_D10 import FAMILIES, parameters
from tests.census.discovery_census_D10 import choices
from tests.census.support_census_D10 import snapshot
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
FAMILY = FAMILIES[2]
LIVE = {"applied", "approved"}


def test_crew_choices_and_public_commands_cannot_outgrow_the_reviewed_matrix():
    import inspect
    assert tuple(value for value, _ in EventCrewMember._meta.get_field("state").flatchoices) == FAMILY.states
    assert set(service.ACTIVE_CREW_ASSIGNMENT_STATES) == LIVE
    # The runtime fence now wraps every helper of the module too (all carry __wrapped__), so the public commands are
    # the functions the SOURCE decorates with @event_write, read from the AST (EVT-NOTIFY-2 item 6).
    import ast
    tree = ast.parse(inspect.getsource(service))
    assert {node.name for node in tree.body if isinstance(node, ast.FunctionDef) and any(
        "event_write" in ast.dump(decorator) for decorator in node.decorator_list)} == {
        "signup", "add", "decide", "end", "update", "reorder"}
    # Reorder is a non-state command. It remains outside this field/writer credit.
    assert FAMILY.commands == ("approve", "decline", "withdraw", "remove", "update")


def crew_world():
    w = world()
    HackathonConfig.objects.filter(event=w.event).update(enabled=False)
    EventParticipationSettings.objects.update_or_create(event=w.event, defaults={
        "makerspace": w.space, "crew_signup_open": True, "crew_approval_required": True})
    return w


def incoming(w, state):
    row = service.signup(w.event, actor=w.actor, crew_role="D10")
    assert (row.state, row.version, row.registration_id) == ("applied", 1, None)
    if state in {"approved", "declined"}:
        row = service.decide(w.event, actor=w.actor, crew_id=row.pk,
                             approve=state == "approved", expected_version=row.version)
    elif state in {"withdrawn", "removed"}:
        row = service.end(w.event, actor=w.actor, crew_id=row.pk, own=state == "withdrawn")
    assert row.state == state
    return row


def invoke(w, row, command, *, version=None):
    version = row.version if version is None else version
    if command in {"approve", "decline"}:
        return service.decide(w.event, actor=w.actor, crew_id=row.pk,
                              approve=command == "approve", expected_version=version)
    if command in {"withdraw", "remove"}:
        return service.end(w.event, actor=w.actor, crew_id=row.pk, own=command == "withdraw")
    return service.update(w.event, actor=w.actor, crew_id=row.pk, expected_version=version, crew_role="Changed")


def assert_notice_since(offset, w, row, event):
    rows = list(NotificationEnvelope.objects.order_by("pk")[offset:])
    assert [(item.makerspace_id, item.recipient_id, item.audience, item.feature, item.stream,
             item.event, item.source_kind, item.source_id, item.revision, item.subject_id, item.context)
            for item in rows] == [(w.space.pk, w.actor.pk, "requester", "events", "events",
                event, "events.crew", str(row.pk), str(row.version), str(row.pk),
                {"event_id": w.event.pk, "crew_id": row.pk})]


@pytest.mark.parametrize("source,command", parameters(FAMILY))
def test_crew_command_from_every_live_state(source, command):
    w = crew_world()
    row = incoming(w, source)
    before = snapshot()
    audits, notices, payments = AuditLog.objects.count(), NotificationEnvelope.objects.count(), Payment.objects.count()
    old = EventCrewMember.objects.filter(pk=row.pk).values().get()
    allowed = source == "applied" if command in {"approve", "decline"} else source in LIVE
    if not allowed:
        with pytest.raises(ProgrammeError) as failure:
            invoke(w, row, command)
        message = "Only a pending sign-up can be decided." if command in {"approve", "decline"} else "This crew role has already ended."
        assert response_pair(workflow_exception_handler(failure.value, {})) == (409, "invalid_transition")
        assert failure.value.detail == {"code": "invalid_transition", "detail": message, "fields": {}}
        assert snapshot() == before
        return
    result = invoke(w, row, command)
    target = {"approve": "approved", "decline": "declined", "withdraw": "withdrawn", "remove": "removed", "update": source}[command]
    saved = EventCrewMember.objects.filter(pk=row.pk).values().get()
    assert (result.pk, result.state, result.version) == (row.pk, target, row.version + 1)
    changes = {"state": target, "version": row.version + 1}
    if command in {"approve", "decline"}:
        assert result.decided_at is not None
        changes.update(decided_by_id=w.actor.pk, decided_at=result.decided_at)
    if command == "approve":
        assert result.registration_id is not None
        changes["registration_id"] = result.registration_id
    if command == "update":
        changes["crew_role"] = "Changed"
    assert saved == {**old, **changes}
    expected = ["event.crew." + {"approve": "approved", "decline": "declined", "withdraw": "withdrawn",
                               "remove": "removed", "update": "updated"}[command]]
    if command == "approve":
        expected.insert(0, "event.crew.place_created")
    if source == "approved" and command in {"withdraw", "remove"}:
        expected[:0] = ["event.registration_cancelled", "event.crew.place_released"]
    assert actions_since(audits) == expected
    if command in {"approve", "decline"}:
        assert_notice_since(notices, w, result, "crew_decided")
    elif source == "approved" and command in {"withdraw", "remove"}:
        # Releasing the place cancels its registration, and that lifecycle notice is now actually written
        # (staff room row, the staff actor, the registrant): exactly these three, nothing else.
        assert sorted(((e.event, e.audience, e.recipient_id, e.source_kind)
                       for e in NotificationEnvelope.objects.order_by("pk")[notices:]), key=str) == sorted([
            ("registration_cancelled", "staff", None, "legacy.lifecycle"),
            ("registration_cancelled", "staff", w.actor.pk, "events.lifecycle"),
            ("registration_cancelled", "requester", w.actor.pk, "events.lifecycle")], key=str)
    else:
        assert NotificationEnvelope.objects.count() == notices
    assert Payment.objects.count() == payments
    if result.registration_id:
        place = EventRegistration.objects.get(pk=result.registration_id)
        released = command in {"withdraw", "remove"}
        assert (place.event_id, place.member_id, place.is_crew, place.status, place.quoted_amount,
                place.discount_amount, place.ticket_type_id, place.promo_code_id) == (
            w.event.pk, w.actor.pk, True, "cancelled" if released else "registered", 0, 0, None, None)
        assert (place.calendar_sequence, place.version) == (2 if released else 1, 2 if released else 1)
    # The three lifecycle envelopes above carry their delivery rows (only on a released place).
    deliveries = ("integrations.NotificationDelivery",) if source == "approved" and command in {"withdraw", "remove"} else ()
    assert_other_models_unchanged(before, row._meta.label, "events.EventRegistration", "audit.AuditLog",
                                 "integrations.NotificationEnvelope", *deliveries)
    after = snapshot()
    with pytest.raises(ProgrammeError) as replay:
        invoke(w, row, command)
    code = "invalid_transition" if command in {"withdraw", "remove"} else "stale_version"
    assert response_pair(workflow_exception_handler(replay.value, {})) == (409, code)
    if code == "stale_version":
        assert replay.value.detail == {"code": code, "detail": "This crew row changed. Refresh it.",
                                       "fields": {}, "current_version": result.version}
    else:
        assert replay.value.detail == {"code": code, "detail": "This crew role has already ended.", "fields": {}}
    assert snapshot() == after


@pytest.mark.parametrize("source", choices(EventCrewMember, "state"))
@pytest.mark.parametrize("creation", ["signup_review", "signup_auto", "add"])
def test_crew_creation_and_duplicate_from_every_live_state(source, creation):
    w = crew_world()
    previous = incoming(w, source)
    prior = EventCrewMember.objects.filter(pk=previous.pk).values().get()
    if creation == "signup_auto":
        EventParticipationSettings.objects.filter(event=w.event).update(crew_approval_required=False)
    before = snapshot()
    count, audits, notices, payments = (EventCrewMember.objects.count(), AuditLog.objects.count(),
                                      NotificationEnvelope.objects.count(), Payment.objects.count())
    def create():
        if creation == "add":
            return service.add(w.event, actor=w.actor, member=w.actor, crew_role="New")
        return service.signup(w.event, actor=w.actor, crew_role="New")
    if source in LIVE:
        with pytest.raises(ProgrammeError) as failure:
            create()
        assert response_pair(workflow_exception_handler(failure.value, {})) == (409, "crew_exists")
        assert failure.value.detail == {"code": "crew_exists", "fields": {}, "detail": (
            "This person is already on the crew." if creation == "add" else "You already signed up for this crew.")}
        assert snapshot() == before
        return
    result = create()
    approved = creation != "signup_review"
    assert EventCrewMember.objects.count() == count + 1
    assert (result.state, result.version, result.member_id, result.origin, result.crew_role) == (
        "approved" if approved else "applied", 2 if approved else 1, w.actor.pk,
        "staff" if creation == "add" else "signup", "New")
    previous.refresh_from_db()
    assert previous.state == source
    assert EventCrewMember.objects.filter(pk=previous.pk).values().get() == prior
    expected = [] if creation == "add" else ["event.crew.signed_up"]
    if approved:
        expected += ["event.crew.place_created", "event.crew.approved"]
        assert (result.registration.status, result.registration.is_crew, result.registration.quoted_amount) == ("registered", True, 0)
    else:
        assert result.registration_id is None
    assert actions_since(audits) == expected
    assert Payment.objects.count() == payments
    if creation == "add":
        assert_notice_since(notices, w, result, "crew_invited")
    elif source == "approved" and command in {"withdraw", "remove"}:
        # Releasing the place cancels its registration, and that lifecycle notice is now actually written
        # (staff room row, the staff actor, the registrant): exactly these three, nothing else.
        assert sorted(((e.event, e.audience, e.recipient_id, e.source_kind)
                       for e in NotificationEnvelope.objects.order_by("pk")[notices:]), key=str) == sorted([
            ("registration_cancelled", "staff", None, "legacy.lifecycle"),
            ("registration_cancelled", "staff", w.actor.pk, "events.lifecycle"),
            ("registration_cancelled", "requester", w.actor.pk, "events.lifecycle")], key=str)
    else:
        assert NotificationEnvelope.objects.count() == notices
    assert_other_models_unchanged(before, result._meta.label, "events.EventRegistration", "audit.AuditLog",
                                 "integrations.NotificationEnvelope")
    after = snapshot()
    with pytest.raises(ProgrammeError) as replay:
        create()
    assert response_pair(workflow_exception_handler(replay.value, {})) == (409, "crew_exists")
    assert snapshot() == after
