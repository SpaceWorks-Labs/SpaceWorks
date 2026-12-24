"""backend-B24 r2 F1: ``bind(None)`` opens the lookup inside a transaction too, and only for that lookup.

Settings are transaction-local, so without a reset an "open" statement still runs under the space bound before it.
"""
from types import SimpleNamespace

import pytest
from django.db import transaction

from apps.organizations.audience import owned_space_ids
from apps.organizations.models import OrganizationMakerspace
from apps.tenant_rls import wrapper
from apps.tenant_rls.context import bind, capability_context, current, reach_context, tenant_context


class _Connection:
    """Just enough of a Django connection inside ``atomic``: it records what reaches the server."""

    in_atomic_block, autocommit, needs_rollback = True, True, False
    _tenant_rls_dirty = _tenant_rls_session_dirty = False

    def __init__(self, fail=False):
        self.sent, self.fail = [], fail
        self.connection = self

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None, many=False, context=None):
        if self.fail:
            raise RuntimeError("connection lost")
        self.sent.append(sql)


@pytest.fixture
def wire(monkeypatch):
    def build(**options):
        db = _Connection(**options)
        monkeypatch.setattr(wrapper, "connections", SimpleNamespace(all=lambda **_: [db]))
        monkeypatch.setattr(wrapper, "statement_mode", lambda _db: "enforce")
        monkeypatch.setattr(wrapper, "probe_role", lambda: "")
        monkeypatch.setattr("apps.tenant_rls.wrapper._role_sql", lambda **_: "")
        return db, lambda sql: wrapper.rls_execute_wrapper(db.execute, sql, None, False, {"connection": db})
    return build


def test_opening_inside_a_transaction_clears_the_outer_settings_first(wire):
    db, run = wire()
    with tenant_context(1):
        run("SELECT bound")
        with bind(None):
            run("SELECT open")
        run("SELECT bound again")
    assert db.sent[1:3] == [wrapper.RESET_LOCAL, "SELECT open"]
    assert "'1'" in db.sent[0] and "'1'" in db.sent[4] and db.sent[4].endswith("SELECT bound again")


def test_every_opening_in_one_transaction_resets_again(wire):
    """backend-B24-r3 F5: a rolled-back savepoint restores the settings an earlier reset had cleared."""
    db, run = wire()
    with tenant_context(1):
        run("SELECT bound")
        with pytest.raises(ValueError), bind(None):
            raise ValueError("this savepoint rolls back")
        with bind(None):
            run("SELECT open")
        assert db.sent[-3:-1] == [wrapper.RESET_LOCAL, "SELECT open"]
    db.in_atomic_block, db.autocommit = False, True
    db.sent.clear()
    wrapper.release_connections()
    wrapper.release_connections()
    assert db.sent == [] and db._tenant_rls_dirty is False  # over with the transaction


@pytest.mark.parametrize("inside", [True, False])
def test_the_outer_binding_is_back_after_an_error(wire, inside):
    db, run = wire(fail=not inside)
    with tenant_context(1):
        db._tenant_rls_dirty = True
        with pytest.raises(ValueError), bind(None):
            raise ValueError("lookup failed")
        assert current().scope == {1}
    assert db.needs_rollback is (not inside)  # a reset that failed never lets the transaction go on


def test_reach_context_adds_named_spaces_and_never_opens():
    with reach_context({2}):
        assert current() is None
    with tenant_context(1):
        with reach_context({2}, label="question"):
            assert (current().scope, current().capability, current().label) == ({1, 2}, "", "question")
        assert current().scope == {1}
    with capability_context("collaboration"), reach_context({2}):
        assert current().capability == "collaboration"


@pytest.mark.django_db(transaction=True)
def test_owned_spaces_are_all_found_after_a_bound_query(probe, boxes):
    from tests.events.test_event_organizers import link, make_org
    from tests.tenant_rls.conftest import labels
    a, b = (box.makerspace for box in boxes)
    organization = make_org("b24-open")
    for owned in (a, b):
        link(organization, owned)
    OrganizationMakerspace.objects.filter(organization=organization).update(relationship="owner")
    with tenant_context(a.pk), transaction.atomic():
        assert labels() == ["A box"]
        assert owned_space_ids([organization.pk]) == {a.pk, b.pk}
        assert labels() == ["A box"]  # and the space's own scope is back


@pytest.mark.django_db(transaction=True)
def test_owned_spaces_are_all_found_after_a_rolled_back_savepoint(probe, boxes):
    from tests.events.test_event_organizers import link, make_org
    from tests.tenant_rls.conftest import labels
    a, b = (box.makerspace for box in boxes)
    organization = make_org("b24-savepoint")
    for owned in (a, b):
        link(organization, owned)
    OrganizationMakerspace.objects.filter(organization=organization).update(relationship="owner")
    with tenant_context(a.pk), transaction.atomic():
        assert labels() == ["A box"]
        with pytest.raises(ValueError), transaction.atomic(), bind(None):
            raise ValueError("undone")
        assert owned_space_ids([organization.pk]) == {a.pk, b.pk}


@pytest.mark.django_db(transaction=True)
def test_a_sibling_space_member_registers_through_the_public_route(probe):
    from tests.events.organization_audience_helpers import audience_fixture, local
    from tests.events.ticketing_helpers import event_space, signup
    _venue, _organizations, sources, event, _manager = audience_fixture()
    accepted = signup(event, local(sources[1], "b24-sibling"))
    assert accepted.status_code == 201, accepted.data
    refused = signup(event, local(event_space("b24-unrelated"), "b24-outsider"))
    assert refused.status_code >= 400 and event.registrations.count() == 1
