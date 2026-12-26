"""Decision 2263f: the audit list can be filtered by a person's name, inside the reader's limits."""

import inspect
from types import SimpleNamespace

import pytest
from django.db.models import Q

from apps.accounts import rbac
from apps.admin_api.serializers_audit import AuditLogNameFilterSerializer
from apps.admin_api.views_users import AuditLogListView
from apps.audit.models import AuditLog
from apps.audit.person_filter import filter_person
from apps.audit.serializers_verification import VerificationRequestSerializer

READER = SimpleNamespace(pk=77)


def _sql(monkeypatch, term, spaces, windows=None, known=Q()):
    monkeypatch.setattr("apps.audit.person_filter.open_windows", lambda actor: windows)
    monkeypatch.setattr(rbac, "makerspaces_for_action", lambda actor, action: spaces)
    monkeypatch.setattr("apps.audit.person_filter.known_actor_q", lambda actor: known)
    return str(filter_person(READER, AuditLog.objects.all(), term).query)


def test_every_word_must_match(monkeypatch):
    sql = _sql(monkeypatch, "Ana Silva", {3})
    assert "%ANA%" in sql.upper() and "%SILVA%" in sql.upper()
    assert "membership_id" in sql and "last_name" in sql


def test_rows_about_a_member_need_the_right_to_manage_members_there(monkeypatch):
    assert '"makerspace_id" IN (3)' in _sql(monkeypatch, "Ana", {3})
    nowhere = _sql(monkeypatch, "Ana", set())
    assert "accounts_user" in nowhere and "makerspacemembership" not in nowhere.replace(
        "makerspaces.makerspacemembership", "").lower()


def test_a_platform_superadmin_finds_members_only_through_an_open_window(monkeypatch):
    closed = _sql(monkeypatch, "Ana", {3}, windows=(set(), set()))
    assert "makerspacemembership" not in closed.replace("makerspaces.makerspacemembership", "").lower()
    assert "last_name" in closed  # who did it is a name the row shows
    opened = _sql(monkeypatch, "Ana", {3}, windows=({3}, {44}))
    assert '"user_id" IN (44)' in opened and opened.count('"makerspace_id" IN (3)') == 4


def test_who_did_it_is_found_only_among_known_colleagues(monkeypatch):
    sql = _sql(monkeypatch, "Ana", {3}, known=Q(actor_id__in={4, 77}))
    assert '"actor_id" IN (' in sql and "77" in sql


@pytest.mark.parametrize("term", ["", "   ", None])
def test_no_name_leaves_the_list_alone(term):
    rows = AuditLog.objects.all()
    assert filter_person(READER, rows, term) is rows


def test_the_name_is_applied_after_the_readers_limits():
    source = inspect.getsource(AuditLogListView.get_queryset)
    assert source.index("scope_audit_members(") < source.index("filter_person(")


def test_the_name_is_bounded_and_never_part_of_a_verification():
    assert not AuditLogNameFilterSerializer(data={"person": "a" * 101}).is_valid()
    assert AuditLogNameFilterSerializer(data={"person": "Ana"}).is_valid()
    assert "person" not in VerificationRequestSerializer().fields


@pytest.mark.django_db
def test_a_limited_reader_finds_nobody_outside_their_group():
    from apps.groupings import assign, services
    from apps.makerspaces.models import MakerspaceMembership
    from tests.accounts.account_factories import make_staff
    from tests.events.checkin_helpers import make_member
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    from tests.return_helpers import authenticated_client

    space = live_space("pf-space", MODULE_KEYS)
    admin = make_staff(space, username="pf-admin")
    dim = services.create_dimension(admin, space, name="Region")
    north, south = (services.create_value(admin, dim, name=name) for name in ("North", "South"))
    rows = {}
    for key, value in (("anna", north), ("berta", south)):
        user = make_member(space, username=f"pf-{key}")
        rows[key] = MakerspaceMembership.objects.get(makerspace=space, user=user)
        assign.set_member_value(admin, rows[key], dim.pk, value.pk)
    lead = make_staff(space, username="pf-lead")
    assign.set_staff_scope(admin, MakerspaceMembership.staff_tracks.get(makerspace=space, user=lead), [north.pk])

    def found(reader, term):
        listed = authenticated_client(reader).get(f"/api/v1/admin/audit-logs?makerspace={space.pk}&person={term}")
        assert listed.status_code == 200
        return {row["id"] for row in listed.data["results"]}

    def about(key):
        return set(AuditLog.objects.filter(makerspace=space, meta__membership_id=rows[key].pk).values_list("pk", flat=True))

    assert about("anna") and about("berta")
    assert about("berta") <= found(admin, "pf-berta") and not about("anna") & found(admin, "pf-berta")
    assert found(admin, "nobody-has-this-name") == set()
    assert found(lead, "pf-berta") == set()
    assert about("anna") <= found(lead, "pf-anna")
