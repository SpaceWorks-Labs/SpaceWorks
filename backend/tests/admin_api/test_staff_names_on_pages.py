"""Decision 2375: a page names who acted only to staff who may know that colleague; the entry itself always stays.

One case per serializer that shows such a name. `unit` stands in for the question "whom does this reader see": the
people are the reader, one colleague of the same unit (NEAR) and one of another unit (FAR). No database.
"""
from types import SimpleNamespace as NS

import pytest
from django.db.models import Q

from apps.accounts import rbac
from apps.accounts.models import User
from apps.admin_api import views_lending_history as lending
from apps.admin_api.minor_consent_rows import _consent_row
from apps.admin_api.serializers_audit import AuditLogSerializer, apply_audit_filters
from apps.admin_api.serializers_machine_access import MachineAccessGrantSerializer
from apps.audit import area_scope
from apps.audit.member_scope import known_actor_q
from apps.audit.models import AuditLog
from apps.audit.person_filter import filter_person
from apps.bookings.serializers_departure import BookingDepartureSerializer
from apps.events import views_checkin_history as checkins
from apps.hardware_requests.direct_loan_serializers import DirectLoanSerializer
from apps.hardware_requests.replay_recovery_serializers import ReplayRecoverySerializer
from apps.machines import views_supervised
from apps.machines.models import Machine, SupervisedSession, SupervisedUse
from apps.machines.serializers_machines import MachineOperatorSerializer
from apps.machines.serializers_sessions import SessionAmendmentSerializer
from apps.machines.serializers_workshop import SupervisedSessionSerializer
from apps.machines.views_tagout import TagOutRowSerializer
from apps.makerspaces import colleague_names
from apps.makerspaces.colleague_names import namer
from apps.notifications.serializers_notices import SpaceNoticeStaffSerializer
from apps.payments.donations.models import SponsorPerk
from apps.payments.donations.serializers_sponsors import PerkSerializer
from tests.admin_api.test_unit_scope_shared_lists import (  # noqa: F401
    A, ACTOR, FAR, HIDDEN, NEAR, NOW, PEOPLE, _user, limits, unit,
)

NAMES = ["user3", "user4", "user9"]
MACHINE = NS(makerspace_id=7)


def _loan(user):
    return NS(makerspace_id=7, request=NS(issued_by=user))


#: (serializer, method, the row somebody acted on, the action that opens the page)
SHOWN = {
    "machine access": (MachineAccessGrantSerializer, "get_granted_by_name",
                       lambda user: NS(makerspace_id=7, granted_by=user), A.MANAGE_MACHINES),
    "operators": (MachineOperatorSerializer, "get_assigned_by_username",
                  lambda user: NS(machine=MACHINE, assigned_by=user), A.MANAGE_MACHINES),
    "tagged out": (TagOutRowSerializer, "get_started_by_name",
                   lambda user: NS(machine=MACHINE, started_by=user), A.MANAGE_MACHINES),
    "released": (TagOutRowSerializer, "get_ended_by_name",
                 lambda user: NS(machine=MACHINE, ended_by=user), A.MANAGE_MACHINES),
    "session change": (SessionAmendmentSerializer, "get_actor_name",
                       lambda user: NS(session=MACHINE, actor=user, actor_id=user.pk), A.MANAGE_MACHINES),
    "departure": (BookingDepartureSerializer, "get_recorded_by",
                  lambda user: NS(booking=NS(space=NS(makerspace_id=7)), actor=user), A.MANAGE_BOOKINGS),
    "notice": (SpaceNoticeStaffSerializer, "get_created_by_name",
               lambda user: NS(makerspace_id=7, created_by=user), A.MANAGE_MEMBERS),
    "sponsor perk": (PerkSerializer, "get_fulfilled_by_name",
                     lambda user: NS(makerspace_id=7, fulfilled_by=user), A.MANAGE_DONATIONS),
    "failed handover": (ReplayRecoverySerializer, "get_operator_display",
                        lambda user: NS(makerspace_id=7, actor=user), None),
    "failed handover solved": (ReplayRecoverySerializer, "get_resolved_by_display",
                               lambda user: NS(makerspace_id=7, resolved_by=user), None),
}


def _people():
    people = [_user(pk) for pk in PEOPLE]
    for user in people:
        user.first_name = user.username  # the notice shows the full name, else the address
    return people


@pytest.mark.parametrize("place", SHOWN)
def test_a_page_names_only_known_colleagues(place, unit):  # noqa: F811
    serializer, method, row, action = SHOWN[place]

    def names(**context):
        page = serializer(context=context)
        return [getattr(page, method)(row(user)) for user in _people()]
    assert names(actor=ACTOR) == names(request=NS(user=ACTOR)) == NAMES
    unit.narrow = {action} if action else set(unit.held)
    unit.asked.clear()
    assert names(actor=ACTOR) == ["user3", "user4", HIDDEN]
    assert len(unit.asked) == 1, "asked once a page"
    assert names() == [HIDDEN] * 3, "a page that is not told who reads names nobody"


def test_a_direct_loan_names_who_handed_it_out(unit):  # noqa: F811
    def shown():
        page = DirectLoanSerializer(context={"actor": ACTOR})
        return [page.get_issued_by(_loan(user)) for user in (*map(_user, PEOPLE), None)]
    role = User().role
    assert shown() == [*({"username": name, "role": role} for name in NAMES), None]
    unit.narrow = set(unit.held)
    assert shown() == [*({"username": name, "role": role} for name in NAMES[:2]), {"username": HIDDEN, "role": ""}, None]


def test_the_lending_history_names_who_accepted_and_who_handed_out(unit, monkeypatch):  # noqa: F811
    monkeypatch.setattr(lending, "requester_label", lambda *a, **k: "Borrower")
    item = NS(id=1, request_id=2, issued_quantity=1, request=NS(
        makerspace_id=7, requester_id=8, issued_at=NOW, issued_by=_user(FAR), accepted_by=_user(NEAR)))

    def shown():
        row = lending._loan_payload(item, ACTOR, {"actor": ACTOR})
        return row["username"], row["issued_by"]["username"], row["accepted_by"]["username"]
    assert shown() == ("Borrower", "user9", "user4")
    unit.narrow = set(unit.held)
    assert shown() == ("Borrower", HIDDEN, "user4")


def test_a_supervised_session_gives_no_name_and_no_id_of_an_unknown_instructor(unit, monkeypatch):  # noqa: F811
    monkeypatch.setattr(colleague_names, "_staff_ids", lambda space_id: {ACTOR.pk, NEAR, FAR})
    trained_member = 50

    def shown(pk):
        row = SupervisedSession(pk=1, makerspace_id=7, instructor=_user(pk), opened_at=NOW)
        row.machine = Machine(name="Lathe", pk=2, makerspace_id=7)
        row._prefetched_objects_cache = {"participants": [], "uses": [
            SupervisedUse(pk=1, user_id=8, instructor_id=pk, started_at=NOW, session=row)]}
        data = SupervisedSessionSerializer(row, context={"request": NS(user=ACTOR)}).data
        return data["instructor"], data["instructor_name"], data["uses"][0]["instructor"]
    assert shown(FAR) == (FAR, "user9", FAR)
    unit.narrow = {A.MANAGE_MACHINES}
    assert shown(FAR) == (None, HIDDEN, None)
    assert shown(NEAR) == (NEAR, "user4", NEAR)
    assert shown(trained_member) == (50, "user50", 50), "a member who leads a session stays named (963)"


def test_a_sponsors_perk_gives_no_id_either(unit):  # noqa: F811
    def shown(pk):
        data = PerkSerializer(SponsorPerk(pk=1, makerspace_id=7, fulfilled_by=_user(pk)), context={"actor": ACTOR}).data
        return data["fulfilled_by"], data["fulfilled_by_name"]
    assert shown(FAR) == (FAR, "user9")
    unit.narrow = {A.MANAGE_DONATIONS}
    assert shown(FAR) == (None, HIDDEN)
    assert shown(NEAR) == (NEAR, "user4")


def test_a_guardian_consent_names_the_guardian_always(unit):  # noqa: F811
    consent = NS(pk=1, terms_version=1, method="desk", signed_at=NOW, valid_until=NOW, revoked_at=NOW, signed_name="",
                 guardian_user=_user(60), guardian_user_id=60, recorded_by=_user(NEAR), recorded_by_id=NEAR,
                 revoked_by=_user(FAR), revoked_by_id=FAR)

    def shown():
        row = _consent_row(consent, NOW, namer(ACTOR, 7, A.MANAGE_MEMBERS))
        return row["signer"], row["recorded_by_name"], row["revoked_by_name"]
    assert shown() == ("user60", "user4", "user9")
    unit.narrow = {A.MANAGE_MEMBERS}
    assert shown() == ("user60", "user4", HIDDEN)


def test_the_check_in_list_names_who_stood_at_the_door(unit, monkeypatch):  # noqa: F811
    class People(list):
        def filter(self, pk__in):
            return People(user for user in self if user.pk in pk__in)

        def only(self, *fields):
            return self
    monkeypatch.setattr(checkins, "User", NS(objects=People(map(_user, PEOPLE))))
    rows = [NS(checkin_actor_id=pk) for pk in (*PEOPLE, None)]
    assert checkins._actor_names(rows, ACTOR, 7) == dict(zip(PEOPLE, NAMES))
    unit.narrow = {A.MANAGE_EVENTS}
    assert checkins._actor_names(rows, ACTOR, 7) == dict(zip(PEOPLE, ["user3", "user4", HIDDEN]))


def _entry(pk, space=7):
    return AuditLog(pk=1, action="request.issued", makerspace_id=space, actor=pk and _user(pk), meta={}, created_at=NOW)


def test_an_audit_entry_stays_and_hides_only_who_did_it(unit, monkeypatch):  # noqa: F811
    monkeypatch.setattr("apps.audit.presentation.target_link", lambda row: None)

    def shown(entry):
        data = AuditLogSerializer(entry, context={"request": NS(user=ACTOR)}).data
        assert data["action"] == "request.issued"
        return data["actor"], data["actor_display"]
    assert shown(_entry(FAR)) == (FAR, "user9")
    unit.narrow = {A.MANAGE_MEMBERS}
    assert [shown(_entry(pk)) for pk in PEOPLE] == [(3, "user3"), (NEAR, "user4"), (None, HIDDEN)]
    assert shown(_entry(None)) == (None, None)
    assert shown(_entry(FAR, space=None)) == (FAR, "user9"), "the platform's own entry, read by the superadmin only"


@pytest.fixture
def spaces(unit, monkeypatch):  # noqa: F811
    """The reader reads the audit log of spaces 7 and 8; `spaces.limited` are those where they reach one unit only."""
    unit.limited = set()
    monkeypatch.setattr(area_scope, "audit_reader_spaces", lambda actor: {7, 8})
    monkeypatch.setattr(colleague_names, "visible_user_ids",
                        lambda actor, space_id, action: {NEAR} if space_id in unit.limited else None)
    return unit


@pytest.mark.parametrize("space_id", [None, 7])  # the audit list, and the feed of one space, which a superadmin reads too
def test_an_unlimited_reader_finds_everybody_who_did_something(spaces, space_id):
    """The filter adds no condition at all: `~Q(space) | Q()` once became `~Q(space)` and dropped every row."""
    assert known_actor_q(ACTOR, space_id) == Q()
    rows = AuditLog.objects.filter(makerspace_id=7)
    found = apply_audit_filters(rows, {"actor": FAR}, lambda: known_actor_q(ACTOR, space_id))
    assert str(found.query) == str(rows.filter(actor_id=FAR).query)


def test_an_unlimited_reader_finds_who_did_it_by_name(spaces, monkeypatch):
    monkeypatch.setattr("apps.audit.person_filter.open_windows", lambda actor: None)
    monkeypatch.setattr(rbac, "makerspaces_for_action", lambda actor, action: {7})
    sql = str(filter_person(ACTOR, AuditLog.objects.filter(makerspace_id=7), "Ana").query)
    assert "%ANA%" in sql.upper() and "NOT (" not in sql
    spaces.limited = {7}
    assert "NOT (" in str(filter_person(ACTOR, AuditLog.objects.filter(makerspace_id=7), "Ana").query)


@pytest.mark.parametrize("space_id", [None, 7])
def test_a_limited_reader_finds_only_who_they_may_know(spaces, space_id):
    spaces.limited = {7}
    assert known_actor_q(ACTOR, space_id) == ~Q(makerspace_id=7) | Q(actor_id__in={ACTOR.pk, NEAR})  # space 8 stays open


def test_only_a_filter_by_person_asks_who_is_known(spaces):
    apply_audit_filters(AuditLog.objects.all(), {"action": "request.issued"}, lambda: pytest.fail("nobody asked"))


@pytest.mark.parametrize("view, step", [(views_supervised.SupervisedUseStartView, "start_use"),
                                        (views_supervised.SupervisedUseEndView, "end_use")])
def test_starting_or_ending_a_supervised_use_gives_no_id_of_an_unknown_instructor(view, step, unit, monkeypatch):  # noqa: F811
    monkeypatch.setattr(colleague_names, "_staff_ids", lambda space_id: {ACTOR.pk, NEAR, FAR})
    use = SupervisedUse(pk=1, user_id=8, instructor_id=FAR, started_at=NOW,
                        session=SupervisedSession(pk=2, makerspace_id=7, instructor_id=FAR))
    monkeypatch.setattr(views_supervised, "_session", lambda *a: use.session)
    monkeypatch.setattr(views_supervised, "_user", lambda *a, **_more: None)
    monkeypatch.setattr(views_supervised.supervised, step, lambda *a, **k: use)
    monkeypatch.setattr(SupervisedUse, "objects", NS(select_related=lambda *a: NS(filter=lambda **k: NS(first=lambda: use))))

    def shown():
        return view().post(NS(user=ACTOR, data={"user_id": 8}), 1).data["instructor"]
    assert shown() == FAR
    unit.narrow = {A.MANAGE_MACHINES}
    assert shown() is None
    use.instructor_id = NEAR
    assert shown() == NEAR
