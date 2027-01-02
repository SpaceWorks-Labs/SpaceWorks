"""unit-scope-wider-4b L3 (decision 2301): approving a contributor role or shift never gives more than an invitation would.

Helper access from a role or a shift covers the whole event. Staff limited to one unit may not give that by
invitation, so they may not give it by approving either. Work without any access stays theirs to approve. The
database-free cases call the real functions with the queries stubbed; the last case needs PostgreSQL.
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.accounts.rbac import Action
from apps.events.contributions import management_workflow, role_policy, shift_workflow, sources
from apps.events.contributions.errors import ProgrammeError
from apps.makerspaces import member_unit_scope
from tests.admin_api.unit_scope_3_support import ACTOR, SPACE, limits  # noqa: F401

EVENT = NS(pk=5, makerspace_id=SPACE.pk, makerspace=SPACE, ends_at=None)
LOCKS = NS(account_ids=(ACTOR.pk, 9), event_id=5, tenant_ids=(SPACE.pk,))


@pytest.fixture(autouse=True)
def authority(request, monkeypatch):
    """The approver runs the event; only the unit limit is in question. The database case asks the real rules."""
    if request.node.get_closest_marker("django_db"):
        return
    for name in ("can", "can_manage_grants", "_active", "require"):
        monkeypatch.setattr(sources.event_authority, name, lambda *args, **kwargs: True)


def code(call, *args, **kwargs):
    with pytest.raises(ProgrammeError) as caught:
        call(*args, **kwargs)
    return caught.value.status_code, caught.value.detail["code"]


class _Rows:
    """An entitlement table with nothing in it that remembers what is created."""

    def __init__(self):
        self.made = []

    def select_for_update(self):
        return self

    def filter(self, **_where):
        return self

    def first(self):
        return None

    def values_list(self, *_args, **_kwargs):
        return []

    def create(self, **values):
        self.made.append(values)
        return NS(makerspace=SPACE, **values)


@pytest.fixture
def written(monkeypatch):
    rows = _Rows()
    monkeypatch.setattr(sources, "EventGrantEntitlement", NS(objects=rows))
    monkeypatch.setattr(sources, "_require_locks", lambda *args: None)
    monkeypatch.setattr(sources, "get_object_or_404", lambda *args, **kwargs: ACTOR)
    monkeypatch.setattr(sources, "record", lambda *args, **kwargs: None)
    monkeypatch.setattr(sources, "ports", lambda: NS(grants=NS(
        ensure_container_locked=lambda **kwargs: 1, write_display_union_locked=lambda **kwargs: None)))
    return rows.made


@pytest.mark.parametrize("kind", ["role", "shift"])
def test_the_source_of_access_is_not_written_for_a_limited_approver(limits, written, kind):  # noqa: F811
    row = NS(event_id=5, makerspace_id=SPACE.pk, member_id=9)
    limits.narrow = {Action.MANAGE_EVENTS}
    assert code(sources._sync, row=row, kind=kind, desired=("check_in",), actor_id=3, locks=LOCKS) == (403, "unit_scope_forbids")
    assert not written
    sources._sync(row=row, kind=kind, desired=(), actor_id=3, locks=LOCKS)  # a role with no access, or taking it away
    limits.narrow = set()
    sources._sync(row=row, kind=kind, desired=("check_in",), actor_id=3, locks=LOCKS)
    assert [made["permissions"] for made in written] == [["check_in"]]


def _auto(monkeypatch, role, preset):
    done = []
    monkeypatch.setattr(role_policy, "get_object_or_404", lambda *args, **kwargs: ACTOR)
    monkeypatch.setattr(role_policy, "approve_locked", lambda **kwargs: done.append(kwargs["row"].role))
    row = NS(role=role, save=lambda **kwargs: None)
    posting = NS(permission_issuer_id=ACTOR.pk, permission_preset=preset)
    return (lambda: role_policy.auto_approve_locked(row=row, posting=posting, event=EVENT, locks=LOCKS)), done


@pytest.mark.parametrize("role,preset", [("volunteer", ["check_in"]), ("mentor", ["mentor_queue"]), ("mentor", [])])
def test_a_posting_stops_approving_by_itself_when_its_issuer_is_limited(limits, monkeypatch, role, preset):  # noqa: F811
    call, done = _auto(monkeypatch, role, preset)
    limits.narrow = {Action.MANAGE_EVENTS}
    assert code(call) == (403, "permission_subset") and not done
    limits.narrow = set()
    call()
    assert done == [role]


def test_a_volunteer_posting_without_access_still_approves_by_itself(limits, monkeypatch):  # noqa: F811
    call, done = _auto(monkeypatch, "volunteer", [])
    limits.narrow = {Action.MANAGE_EVENTS}
    call()
    assert done == ["volunteer"]


def test_the_wait_list_skips_a_shift_whose_issuer_is_limited(limits, monkeypatch):  # noqa: F811
    """`promote_locked` carries on after `permission_subset` only; any other refusal would undo somebody's withdrawal."""
    monkeypatch.setattr(shift_workflow, "_requirements", lambda *args: None)

    class Reached(Exception):
        pass

    def conflicts(**_kwargs):
        raise Reached
    monkeypatch.setattr(shift_workflow, "conflicts", conflicts)
    shift = NS(permission_preset=["check_in"], posting=NS(permission_issuer=ACTOR), event=EVENT, makerspace_id=SPACE.pk)
    args = (NS(member_id=9, pk=1), shift, NS(state="approved"), ACTOR, LOCKS)
    limits.narrow = {Action.MANAGE_EVENTS}
    assert code(shift_workflow._approve_locked, *args, automated=True) == (403, "permission_subset")
    limits.narrow = set()
    with pytest.raises(Reached):
        shift_workflow._approve_locked(*args, automated=True)


def test_a_limited_approver_puts_nobody_on_the_wait_list_of_a_shift_that_gives_access(limits, monkeypatch):  # noqa: F811
    """wider-4-r6 F1: from there the next free place gives the access in the name of the posting's issuer."""
    monkeypatch.setattr(shift_workflow, "_requirements", lambda *args: None)
    monkeypatch.setattr(shift_workflow, "conflicts", lambda **kwargs: False)
    monkeypatch.setattr(shift_workflow, "remaining_locked", lambda shift, booked: shift.capacity - booked)
    monkeypatch.setattr(shift_workflow.commands, "changed", lambda row, **values: vars(row).update(values) or row)
    taken = NS(filter=lambda **kwargs: NS(exclude=lambda **kwargs: NS(count=lambda: 1)))

    def approve(preset):
        signup = NS(member_id=9, pk=1, state="applied")
        shift = NS(permission_preset=preset, posting=NS(permission_issuer=BOSS), event=EVENT, makerspace_id=SPACE.pk,
                   capacity=1, waitlist_enabled=True, signups=taken)
        try:
            shift_workflow._approve_locked(signup, shift, NS(state="approved"), ACTOR, LOCKS)
        except ProgrammeError as exc:
            return exc.status_code, exc.detail["code"], signup.state
        return signup.state
    limits.narrow = {Action.MANAGE_EVENTS}
    assert approve(["check_in"]) == (403, "unit_scope_forbids", "applied")
    assert approve([]) == "waitlisted"
    limits.narrow = set()
    assert approve(["check_in"]) == "waitlisted"


@pytest.mark.parametrize("fields,allowed", [
    ({"role": "volunteer", "permission_preset": ["check_in"], "approval_required": True}, False),
    ({"role": "mentor", "permission_preset": [], "approval_required": False}, False),
    ({"role": "mentor", "permission_preset": [], "approval_required": True}, True),
    ({"role": "volunteer", "permission_preset": [], "approval_required": False}, True),
])
def test_a_limited_organiser_puts_no_access_in_a_posting(limits, monkeypatch, fields, allowed):  # noqa: F811
    saved = []

    class Posting(NS):
        def save(self):
            saved.append(self.role)

        @property
        def permission_issuer_id(self):
            return self.permission_issuer.pk
    monkeypatch.setattr(management_workflow, "EventRolePosting", lambda **kwargs: Posting(
        role=None, requirements={}, closes_at=None, state="draft", permission_preset=[], approval_required=True))
    monkeypatch.setattr(management_workflow, "requirements", lambda value: value)
    monkeypatch.setattr(management_workflow, "_valid", lambda row: None)
    monkeypatch.setattr(management_workflow.commands, "run", lambda **kwargs: kwargs["mutate"](EVENT, LOCKS))
    payload = {"operation_id": "x", "expected_version": 0, "title": "Crew", "opens_at": None, "closes_at": None, **fields}
    limits.narrow = {Action.MANAGE_EVENTS}
    if allowed:
        management_workflow.save_posting(actor=ACTOR, event_id=5, payload=payload)
        assert saved
        return
    assert code(management_workflow.save_posting, actor=ACTOR, event_id=5, payload=payload) == (403, "unit_scope_forbids")
    assert not saved
    limits.narrow = set()
    management_workflow.save_posting(actor=ACTOR, event_id=5, payload=payload)
    assert saved


BOSS = NS(pk=8)
NOW, DAY = timezone.now(), timedelta(days=1)


def _saved(monkeypatch, command, **row):
    """Run `command` on a stored row: `call(payload)` saves as ACTOR and returns the row, `saved` counts the writes."""
    saved = []

    class Row(NS):
        kind, version, state, requirements, capacity = "volunteer", 1, "open", {}, 5
        opens_at, closes_at, signup_deadline = NOW - 3 * DAY, NOW + DAY, NOW + DAY
        starts_at, ends_at = NOW + 5 * DAY, NOW + 6 * DAY
        approved = waitlisted = 0
        bookings = NS(exists=lambda: False, filter=lambda **kwargs: NS(count=lambda: 0, exists=lambda: False))

        @property
        def signups(self):
            def rows(state):
                return NS(count=lambda: getattr(self, state), exists=lambda: bool(getattr(self, state)))
            return NS(exists=lambda: bool(self.approved + self.waitlisted), filter=rows)

        def save(self):
            saved.append(self)

        @property
        def permission_issuer_id(self):
            return self.permission_issuer.pk
    stored = {"row": Row(**row)}
    postings = {1: NS(permission_preset=["check_in"]), 2: NS(permission_preset=["check_in"])}
    event = NS(pk=5, makerspace_id=SPACE.pk, makerspace=SPACE, starts_at=NOW - 9 * DAY, ends_at=NOW + 9 * DAY)

    def found(model, *args, pk=None, **kwargs):
        shift = command is management_workflow.save_shift
        return postings[pk] if shift and model is management_workflow.EventRolePosting else stored["row"]
    monkeypatch.setattr(management_workflow, "get_object_or_404", found)
    for name in ("EventRolePosting", "EventShift", "EventRoleAssignment"):
        rows = NS(select_for_update=lambda: NS(filter=lambda **kwargs: NS(order_by=lambda *args: [])),
                  filter=lambda **kwargs: NS(values_list=lambda *args, **kwargs: []))
        model = type(name, (), {"objects": rows, "__new__": lambda cls, **kwargs: Row(
            posting_id=None, permission_preset=[], approval_required=True)})
        monkeypatch.setattr(management_workflow, name, model)
    monkeypatch.setattr(management_workflow, "check_version", lambda *args: None)
    monkeypatch.setattr(management_workflow, "requirements", lambda value: value)
    monkeypatch.setattr(management_workflow, "require_capacity_edit", lambda *args, **kwargs: None)
    monkeypatch.setattr(management_workflow, "_valid", lambda row: None)
    monkeypatch.setattr(shift_workflow, "promote_locked", lambda **kwargs: None)
    monkeypatch.setattr(shift_workflow, "transition_scope", lambda **kwargs: ((), ()))
    monkeypatch.setattr(management_workflow.commands, "run", lambda **kwargs: kwargs["mutate"](event, LOCKS))

    def call(fields, **ids):
        stored["row"] = Row(**row)
        return command(actor=ACTOR, event_id=5, payload={"operation_id": "x", "expected_version": 0, **fields}, **ids)
    return call, saved


CREW = {"role": "volunteer", "permission_preset": ["check_in"], "approval_required": True}
AUTO = {**CREW, "approval_required": False}
EXPIRED = {"closes_at": NOW - DAY}


@pytest.mark.parametrize("stored,fields,allowed", [
    (CREW, {"approval_required": False}, False),
    ({**CREW, "role": "mentor", "permission_preset": []}, {"approval_required": False}, False),
    ({**CREW, "permission_preset": []}, {"permission_preset": ["check_in"]}, False),
    (CREW, {"permission_preset": ["check_in"], "approval_required": False}, False),
    (CREW, {"title": "New"}, True),
    (CREW, {"title": "New", "permission_preset": ["check_in"], "approval_required": True}, True),
    ({**CREW, "approval_required": False}, {"approval_required": True}, True),
    ({**CREW, "approval_required": False}, {"title": "New", "approval_required": False}, True),
    ({**CREW, "permission_preset": []}, {"approval_required": False}, True),
    ({**AUTO, "state": "draft"}, {"state": "open"}, False),
    ({**AUTO, "state": "closed"}, {"state": "open"}, False),
    ({**AUTO, "role": "mentor", "permission_preset": [], "state": "draft"}, {"state": "open"}, False),
    ({**CREW, "state": "draft"}, {"state": "open"}, True),
    ({**AUTO, "permission_preset": [], "state": "draft"}, {"state": "open"}, True),
    (AUTO, {"state": "open", "title": "New"}, True),
    ({**AUTO, **EXPIRED}, {"closes_at": NOW + 2 * DAY}, False),
    ({**AUTO, **EXPIRED}, {"closes_at": NOW + 2 * DAY, "opens_at": NOW + DAY}, False),
    ({**AUTO, **EXPIRED, "role": "mentor", "permission_preset": []}, {"closes_at": NOW + 2 * DAY}, False),
    (AUTO, {"closes_at": NOW + 2 * DAY}, True),
    ({**AUTO, "opens_at": NOW + DAY / 2}, {"closes_at": NOW + 2 * DAY}, True),
    ({**CREW, **EXPIRED}, {"closes_at": NOW + 2 * DAY}, True),
    ({**AUTO, **EXPIRED, "permission_preset": []}, {"closes_at": NOW + 2 * DAY}, True),
    ({**AUTO, **EXPIRED}, {"title": "New", "closes_at": NOW - DAY}, True),
    ({**AUTO, **EXPIRED, "state": "closed"}, {"closes_at": NOW + 2 * DAY}, True),
])
def test_a_limited_organiser_opens_no_access_on_a_colleagues_posting(
        limits, monkeypatch, stored, fields, allowed):  # noqa: F811
    call, saved = _saved(monkeypatch, management_workflow.save_posting, permission_issuer=BOSS, **stored)
    limits.narrow = {Action.MANAGE_EVENTS}
    if allowed:
        assert call(fields, posting_id=1).permission_issuer is BOSS and len(saved) == 1
        return
    with pytest.raises(ProgrammeError) as caught:
        call(fields, posting_id=1)
    assert caught.value.detail["code"] == "unit_scope_forbids" and not saved
    limits.narrow = set()
    call(fields, posting_id=1)
    assert len(saved) == 1


SHIFT = {"posting_id": 1, "permission_preset": ["check_in"], "approval_required": True}
OPEN_SHIFT, LATE = {**SHIFT, "approval_required": False}, {"signup_deadline": NOW - DAY}
NEW = {"posting_id": 1, "starts_at": NOW + 5 * DAY, "ends_at": NOW + 6 * DAY, "signup_deadline": NOW, "task": "Door"}


@pytest.mark.parametrize("stored,fields,allowed", [
    (None, {**NEW, "permission_preset": ["check_in"], "approval_required": False}, False),
    (None, {**NEW, "permission_preset": ["check_in"]}, False),
    (None, {**NEW, "approval_required": False}, True),
    (SHIFT, {"approval_required": False}, False),
    (SHIFT, {"posting_id": 2}, False),
    ({**SHIFT, "permission_preset": []}, {"permission_preset": ["check_in"]}, False),
    (SHIFT, {"task": "Desk", "capacity": 9, "permission_preset": ["check_in"], "approval_required": True}, True),
    ({**SHIFT, "approval_required": False}, {"approval_required": True}, True),
    (SHIFT, {"state": "closed"}, True),
    ({**SHIFT, "approval_required": False, "state": "closed"}, {"state": "open"}, False),
    ({**SHIFT, "state": "closed"}, {"state": "open"}, True),
    ({**SHIFT, "approval_required": False, "permission_preset": [], "state": "closed"}, {"state": "open"}, True),
    (SHIFT, {"permission_preset": []}, True),
    ({**OPEN_SHIFT, **LATE}, {"signup_deadline": NOW + DAY}, False),
    ({**OPEN_SHIFT, **LATE, "starts_at": NOW - DAY / 2}, {"signup_deadline": NOW + DAY, "starts_at": NOW + 2 * DAY}, False),
    (OPEN_SHIFT, {"signup_deadline": NOW + 2 * DAY}, True),
    ({**SHIFT, **LATE}, {"signup_deadline": NOW + DAY}, True),
    ({**OPEN_SHIFT, **LATE, "permission_preset": []}, {"signup_deadline": NOW + DAY}, True),
    ({**OPEN_SHIFT, **LATE}, {"task": "Desk", "signup_deadline": NOW - DAY}, True),
])
def test_a_limited_organiser_opens_no_access_with_a_shift(limits, monkeypatch, stored, fields, allowed):  # noqa: F811
    call, saved = _saved(monkeypatch, management_workflow.save_shift, **(stored or {}))
    ids = {"shift_id": 1} if stored else {}
    limits.narrow = {Action.MANAGE_EVENTS}
    if not allowed:
        with pytest.raises(ProgrammeError) as caught:
            call(fields, **ids)
        assert caught.value.detail["code"] == "unit_scope_forbids" and not saved
        limits.narrow = set()
    call(fields, **ids)
    assert len(saved) == 1


FULL = {**OPEN_SHIFT, "capacity": 1, "approved": 1}
ASKED, WAITING = {"approval_required": True}, {"waitlisted": 1}


@pytest.mark.parametrize("stored,fields,allowed", [
    (FULL, {"capacity": 2}, False),
    (FULL, {"capacity": 0}, False),
    ({**FULL, **WAITING}, {"capacity": 2}, False),
    ({**FULL, **ASKED, **WAITING}, {"capacity": 2}, False),
    ({**FULL, **WAITING}, {"capacity": 2, "approval_required": True}, False),
    ({**FULL, **ASKED}, {"capacity": 2}, True),
    ({**FULL, "capacity": 2}, {"capacity": 3}, True),
    ({**FULL, **WAITING, "capacity": 2}, {"capacity": 3}, True),
    ({**FULL, "capacity": 0}, {"capacity": 3}, True),
    ({**FULL, **WAITING}, {"task": "Desk", "capacity": 1}, True),
    ({**FULL, **WAITING, "permission_preset": []}, {"capacity": 2}, True),
])
def test_a_limited_organiser_adds_no_place_that_gives_access_to_a_full_shift(
        limits, monkeypatch, stored, fields, allowed):  # noqa: F811
    """wider-4-r6 F2 (decision 2371): one person has the place of the shift, or one of its places."""
    call, saved = _saved(monkeypatch, management_workflow.save_shift, **stored)
    limits.narrow = {Action.MANAGE_EVENTS}
    if not allowed:
        with pytest.raises(ProgrammeError) as caught:
            call(fields, shift_id=1)
        assert caught.value.detail["code"] == "unit_scope_forbids" and not saved
        limits.narrow = set()
    call(fields, shift_id=1)
    assert len(saved) == 1


def test_the_limit_is_asked_for_the_right_to_run_events(monkeypatch):
    asked = []
    monkeypatch.setattr(member_unit_scope, "_is_narrowed", lambda actor, space, action=None: asked.append((space, action)))
    assert not sources.unit_limited(ACTOR, 7)
    assert asked == [(7, Action.MANAGE_EVENTS)]


@pytest.mark.django_db(transaction=True)
def test_approving_a_role_through_the_route_gives_no_access_beyond_the_unit(monkeypatch, settings):
    """Proposed and approved as the screen does it, with the real ports (as test_decision15_coorganizer_journeys)."""
    from django.urls import reverse
    from apps.events.contributions import ports as contributor_ports
    from apps.events.contributions.models import EventRoleAssignment
    from apps.events.contributions.models_roles import EventGrantEntitlement
    from apps.events.contributions.runtime import ContributorPorts
    from tests.admin_api.unit_scope_3_support import three
    from tests.events.ticketing_helpers import open_event
    settings.PII_ENCRYPTION_ENABLED = False
    monkeypatch.setattr(contributor_ports, "_adapter", ContributorPorts())
    world, lead, boss, _unlimit = three("w4b-role", "events.volunteering", modules=("events",))
    event = open_event(world.space)

    def send(client, name, version, body, **kwargs):
        operation = str(uuid4())
        return client.post(reverse(f"events-programme-admin-roles-{name}", kwargs={"pk": event.pk, **kwargs}),
                           {"operation_id": operation, "expected_version": version, **body}, format="json",
                           HTTP_IDEMPOTENCY_KEY=operation)

    def proposed(member, permissions):
        answer = send(lead, "list", 0, {"member_id": member.user_id, "role": "volunteer", "delegated_permissions": permissions})
        assert answer.status_code == 201, answer.content
        return answer.json()
    row = proposed(world.near, ["check_in"])
    refused = send(lead, "approve", row["version"], {}, assignment_id=row["id"])
    assert refused.status_code == 403 and refused.json()["code"] == "unit_scope_forbids", refused.content
    assert EventRoleAssignment.objects.get(pk=row["id"]).state == "proposed"
    assert not EventGrantEntitlement.objects.exists()
    saved = send(boss, "approve", row["version"], {}, assignment_id=row["id"])
    assert saved.status_code == 200, saved.content
    assert EventGrantEntitlement.objects.get(role_assignment_id=row["id"]).permissions == ["check_in"]
    plain = proposed(world.member("w4b-role-plain", world.inside), [])
    assert send(lead, "approve", plain["version"], {}, assignment_id=plain["id"]).status_code == 200


@pytest.mark.django_db(transaction=True)
def test_a_colleagues_posting_gives_no_access_that_a_limited_organiser_opened(monkeypatch, settings):
    """wider-4-r3 F1, inputs 1 and 2, as the screens send them."""
    from django.urls import reverse
    from apps.events.contributions import ports as contributor_ports
    from apps.events.contributions.models_roles import EventGrantEntitlement, EventRoleAssignment, EventRolePosting
    from apps.events.contributions.models_shifts import EventShift, EventShiftSignup
    from apps.events.contributions.runtime import ContributorPorts
    from tests.admin_api.unit_scope_3_support import three
    from tests.events.ticketing_helpers import open_event
    settings.PII_ENCRYPTION_ENABLED = False
    monkeypatch.setattr(contributor_ports, "_adapter", ContributorPorts())
    world, lead, boss, _unlimit = three("w4r3-posting", "events.volunteering", modules=("events",))
    event = open_event(world.space)

    def send(client, method, page, version, body, **kwargs):
        operation = str(uuid4())
        return getattr(client, method)(
            reverse(f"events-programme-admin-{page}", kwargs={"pk": event.pk, **kwargs}),
            {"operation_id": operation, "expected_version": version, **body}, format="json",
            HTTP_IDEMPOTENCY_KEY=operation)

    def refused(answer):
        return answer.status_code == 403 and answer.json()["code"] == "unit_scope_forbids"
    start = event.starts_at
    made = send(boss, "post", "volunteer-postings-list", 0, {
        "role": "volunteer", "title": "Crew", "opens_at": (start - timedelta(days=2)).isoformat(),
        "closes_at": start.isoformat(), "permission_preset": ["check_in"], "approval_required": True})
    assert made.status_code == 201, made.content
    posting = EventRolePosting.objects.get(event=event)

    def patch(client, body):
        posting.refresh_from_db()
        return send(client, "patch", "volunteer-postings-detail", posting.version, body, posting_id=posting.pk)
    shift = {"posting_id": posting.pk, "task": "Door", "starts_at": start.isoformat(),
             "ends_at": (start + timedelta(minutes=30)).isoformat(), "signup_deadline": start.isoformat(),
             "approval_required": False}
    assert refused(patch(lead, {"approval_required": False}))
    assert refused(send(lead, "post", "shifts-list", 0, {**shift, "permission_preset": ["check_in"]}))
    posting.refresh_from_db()
    assert posting.approval_required and not EventShift.objects.exists() and not EventGrantEntitlement.objects.exists()
    renamed = patch(lead, {"title": "Helpers", "permission_preset": ["check_in"], "approval_required": True})
    assert renamed.status_code == 200, renamed.content
    posting.refresh_from_db()
    assert (posting.title, posting.permission_issuer_id) == ("Helpers", world.boss.pk)
    plain = send(lead, "post", "shifts-list", 0, {**shift, "permission_preset": []})
    assert plain.status_code == 201, plain.content
    assert patch(boss, {"approval_required": False}).status_code == 200
    assert refused(patch(lead, {"state": "open"}))  # wider-4-r4 F1: the draft that nobody would approve
    posting.refresh_from_db()
    assert posting.state == "draft"
    assert patch(boss, {"state": "open"}).status_code == 200
    EventRolePosting.objects.filter(pk=posting.pk).update(  # wider-4-r5 F1: expired, opened again by its time
        opens_at=timezone.now() - timedelta(days=2), closes_at=timezone.now() - timedelta(days=1))
    later = {"closes_at": min(start, timezone.now() + timedelta(hours=1)).isoformat()}
    assert refused(patch(lead, later))
    assert patch(boss, later).status_code == 200
    duty = send(boss, "post", "shifts-list", 0, {**shift, "permission_preset": ["check_in"], "capacity": 1,
                                                 "approval_required": True})
    assert duty.status_code == 201, duty.content
    row = EventShift.objects.get(permission_preset=["check_in"])

    def signed_up(member):  # approved for the posting, and applied for the shift
        ids = {"event": event, "makerspace": world.space, "member_id": member.user_id}
        role = EventRoleAssignment.objects.create(posting=posting, role="volunteer", state="approved", **ids)
        return EventShiftSignup.objects.create(shift=row, assignment=role, **ids)

    def approve(client, signup):
        signup.refresh_from_db()
        return send(client, "post", "shift-signup-approve", signup.version, {}, signup_id=signup.pk)

    def places(client, number):
        row.refresh_from_db()
        return send(client, "patch", "shifts-detail", row.version, {"capacity": number}, shift_id=row.pk)
    first, second = signed_up(world.near), signed_up(world.member("w4r6-second", world.inside))
    assert approve(boss, first).status_code == 200
    assert refused(approve(lead, second))  # wider-4-r6 F1: full, so this would only have put them on the wait list
    assert places(boss, 2).status_code == 200
    second.refresh_from_db()
    assert second.state == "applied"
    assert [given.shift_signup_id for given in EventGrantEntitlement.objects.all()] == [first.pk]
    assert places(lead, 1).status_code == 200  # one of the two is free, so this only takes it away
    assert approve(boss, second).status_code == 200
    second.refresh_from_db()
    assert second.state == "waitlisted"
    assert refused(places(lead, 2))  # wider-4-r6 F2
    assert EventGrantEntitlement.objects.count() == 1
    assert places(boss, 2).status_code == 200
    assert {given.shift_signup_id for given in EventGrantEntitlement.objects.all()} == {first.pk, second.pk}
