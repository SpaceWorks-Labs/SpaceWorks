"""aud-security-3-r6 F1: a person can end what is theirs in a paused and in a read-only space (no database)."""
from contextlib import nullcontext
from types import SimpleNamespace as Row
from unittest import mock

import pytest
from django.urls import get_resolver

from apps.accounts import account_deletion as deletion
from apps.makerspaces import servability
from apps.space_controls import personal_rights, write_policy
from apps.tenant_migration import gate_runtime
from tests.space_controls.test_machine_stops_s02b import STATES, _all, request_for, space_in, through_the_gate

pytestmark = [pytest.mark.area_platform]
ENDS = [(name, None, method.lower()) for name, method in personal_rights.ROUTES.items()] + [
    ("member-messaging-consent", {"makerspace": 1, "channel": "sms", "action": "opted_out"}, "post"),
    ("member-preferences", {"feature": "events", "channel": "email", "enabled": False}, "patch")]
STARTS = [
    ("member-messaging-consent", {"makerspace": 1, "channel": "sms", "action": "opted_in"}, "post"),
    ("member-messaging-consent", "no json", "post"),
    ("member-preferences", {"feature": "events", "channel": "email", "enabled": True}, "patch"),
    ("member-preferences", {"feature": "events", "channel": "email", "enabled": 0}, "patch"),
    ("member-membership-consents", {"purpose": "photos"}, "post"),
    ("member-guardian-consent-sign", {}, "post"),
]


def test_the_routes_named_here_exist():
    names = {pattern.name for resolver in get_resolver().url_patterns for pattern in _all(resolver)}
    assert personal_rights.ROUTES.keys() | personal_rights.BODY_ROUTES.keys() | {"member-subject-export-download"} <= names


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize(("name", "body", "method"), ENDS)
def test_ending_something_reaches_its_view(monkeypatch, state, name, body, method):
    with space_in(STATES[state][0]):
        reached, states = through_the_gate(monkeypatch, name, body, method=method)
    assert reached and states == (servability.ACTIVE, servability.SUSPENDED)
    assert servability.servable_states() == (servability.ACTIVE,)


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize(("name", "body", "method"), STARTS)
def test_starting_something_is_refused_as_before(monkeypatch, state, name, body, method):
    with space_in(STATES[state][0]):
        reached, states = through_the_gate(monkeypatch, name, body, method=method)
    assert not reached and states == (servability.ACTIVE,)


def test_a_form_body_is_not_guessed_at():
    request = request_for({"action": "opted_out"})
    request.content_type = "multipart/form-data"
    assert not personal_rights._only_ends(request, "member-messaging-consent")


def test_an_export_made_in_a_read_only_space_can_also_be_downloaded(monkeypatch):
    with space_in(STATES["read-only"][0]):
        assert through_the_gate(monkeypatch, "member-subject-export-download", {})[0]


OWN_DATA = ["member-subject-export-list", "member-subject-export-download", "member-erasure-requests",
            "member-erasure-request-withdraw", "admin-member-data-export", "admin-member-data-export-download",
            "admin-member-erasure-record"]


@pytest.mark.parametrize("name", OWN_DATA)
def test_a_request_about_ones_own_data_is_served_in_a_read_only_space(monkeypatch, name):
    """Decision 2362: asking, preparing, recording, withdrawing and downloading; carrying an erasure out is not among them."""
    assert name in {pattern.name for resolver in get_resolver().url_patterns for pattern in _all(resolver)}
    with space_in(STATES["read-only"][0]):
        assert through_the_gate(monkeypatch, name, {})[0]


@pytest.mark.parametrize("name", ["admin-member-data-export", "admin-member-erasure-record"])
def test_staff_controls_for_data_requests_stay_closed_in_a_paused_space(monkeypatch, name):
    with space_in(STATES["paused"][0]):
        assert not through_the_gate(monkeypatch, name, {})[0]


class Reached(Exception):
    pass


@pytest.fixture
def gated(monkeypatch):
    """What the real gate tells the check (GET) and the request (POST) about space 1; only the look-ups are answered here."""
    found = []

    def note(*args, gated=None, **kwargs):
        found.append(set(gated))
        raise Reached

    gates = deletion._gates
    monkeypatch.setattr(deletion, "assert_write_allowed", gate_runtime._assert_gate_state)
    monkeypatch.setattr(deletion, "tenant_ids", lambda user: {1})
    monkeypatch.setattr(deletion, "organization_ids", lambda user: set())
    monkeypatch.setattr(deletion.transaction, "atomic", nullcontext)
    monkeypatch.setattr("apps.accounts.account_kind_guards.require_member_account", lambda user: None)
    monkeypatch.setattr(deletion, "Organization", mock.MagicMock())
    monkeypatch.setattr(deletion, "collect", note)

    def attempt_gates(ids):
        found.append(gates(ids))
        raise Reached

    def ask(row, gate=None):
        found.clear()
        monkeypatch.setattr(gate_runtime.SourceMigrationGate, "objects", mock.MagicMock())
        gate_runtime.SourceMigrationGate.objects.only.return_value.filter.return_value.first.return_value = gate
        with space_in(row) as _:
            from apps.makerspaces.models import Makerspace
            Makerspace.objects.filter.return_value.values_list.return_value.__iter__ = lambda self: iter(())
            monkeypatch.setattr(deletion, "_gates", gates)
            with pytest.raises(Reached):
                deletion.preview(Row(user=Row(pk=5)))
            monkeypatch.setattr(deletion, "_gates", attempt_gates)
            with pytest.raises(Reached), write_policy.enforcing_read_only():  # as the middleware enters a POST
                deletion._attempt(Row(user=Row(pk=5)))
        return found
    return ask


@pytest.mark.parametrize("state", STATES)
def test_neither_state_stops_an_account_deletion_and_both_answers_agree(gated, state):
    assert gated(STATES[state][0]) == [set(), set()]


@pytest.mark.parametrize("row", [("active", None, ""), *(row for row, _refusal in STATES.values())])
def test_a_space_frozen_for_a_move_still_blocks_both(gated, row):
    Gate = gate_runtime.SourceMigrationGate
    frozen = Row(state=Gate.State.QUIESCED, purpose=Gate.Purpose.MIGRATION, owner_id="x",
                 fencing_token=1, lease_expires_at=None, presign_drain_until=None)
    assert gated(row, frozen) == [{1}, {1}]


def test_the_permit_ends_with_the_deletion(gated):
    gated(STATES["paused"][0])
    assert servability.servable_states() == (servability.ACTIVE,) and not write_policy._permits.get()
