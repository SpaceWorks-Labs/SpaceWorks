"""A restricted or suspended account joins by no way at all (backend-B05-r9 L2). Without a database."""
import re
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from rest_framework.exceptions import ValidationError

from apps.makerspaces import membership_activation as activation
from apps.makerspaces import membership_admission_settings, membership_gating, membership_legacy as legacy
from apps.makerspaces import membership_plan_promise, minors_guard
from apps.makerspaces.models import Makerspace, MembershipRequest
from apps.tenant_migration import gate_runtime

PLAIN = "Your account cannot join this makerspace. Ask the space."
STAFF = "The applicant needs an unrestricted active account."
ROLE = SimpleNamespace(slug="member", pk=4, id=4, granted_actions=[])


def _person(access="restricted", pk=9):
    return SimpleNamespace(pk=pk, access_status=access, is_active=True, email="a@b.test", email_verified_at=1,
                           is_walk_in=False)


def _space():
    return SimpleNamespace(pk=1, membership_policy=Makerspace.MembershipPolicy.OPEN)


@pytest.fixture(autouse=True)
def stubbed_database(monkeypatch):
    requests = MagicMock()
    requests.State, requests.Kind = MembershipRequest.State, MembershipRequest.Kind
    for module, name, value in (
        (activation, "require_member_account", Mock()), (activation, "lock_makerspace", Mock(return_value=_space())),
        (activation, "lock_obligation_owner", lambda user: user), (activation, "MembershipRequest", requests),
        (activation, "audit", MagicMock()), (activation.transaction, "atomic", nullcontext),
        (gate_runtime, "assert_write_allowed", Mock()), (membership_admission_settings, "ensure_join_allowed", Mock()),
        (membership_plan_promise, "promise_holds", Mock(return_value=False)),
        (minors_guard, "require_minor_clearance", Mock()), (membership_gating, "require_module_for_request", Mock()),
        (legacy, "require_member_account", Mock()), (legacy, "lock_makerspace", Mock(return_value=_space())),
        (legacy, "staff_revoked", Mock(return_value=False)), (legacy, "_member_role", Mock(return_value=ROLE)),
    ):
        monkeypatch.setattr(module, name, value)
    return requests


def _refused(call, message):
    with pytest.raises(ValidationError) as refusal:
        call()
    assert str(refusal.value.detail["detail"]) == message


@pytest.mark.parametrize("access", ["restricted", "suspended"])
def test_open_join_without_saved_rules(access):
    _refused(lambda: legacy.legacy_request_membership(_person(access), _space()), PLAIN)


@pytest.mark.parametrize("auto", [True, False], ids=["referral", "staff invitation"])
def test_claiming_an_invitation_without_saved_rules(monkeypatch, auto):
    row = SimpleNamespace(kind=MembershipRequest.Kind.INVITE, state=MembershipRequest.State.INVITED,
                          invite_email="a@b.test", auto_activate_on_claim=auto, assigned_role=ROLE, pk=5,
                          makerspace=_space(), selected_plan=None)
    found = MagicMock()
    found.State, found.Kind = MembershipRequest.State, MembershipRequest.Kind
    found.objects.select_related.return_value.filter.return_value.first.return_value = row
    monkeypatch.setattr(legacy, "MembershipRequest", found)
    _refused(lambda: legacy.legacy_claim_invitation(_person(), 5), PLAIN)


@pytest.mark.parametrize("source", ["open", "referral", "claim", "approval", "import", "staff_create", "walk_in"])
def test_the_one_place_refuses_every_way_in(source):
    person = _person()
    _refused(lambda: activation._activate_membership(person, _space(), person, ROLE, source=source), PLAIN)
    _refused(lambda: activation._activate_membership(_person("active", pk=2), _space(), person, ROLE, source=source),
             STAFF)


def test_an_unrestricted_account_passes(stubbed_database):
    person = _person("active")
    row = SimpleNamespace(pk=5, makerspace_id=1, user_id=9, state="invited", selected_plan=None, save=Mock())
    stubbed_database.objects.select_for_update.return_value.get.return_value = row
    assert activation._activate_membership(person, _space(), person, ROLE, request=row, source="claim") is row


def test_no_way_in_goes_around_that_place():
    """A new place that writes an active membership must be added here on purpose."""
    apps = Path(__file__).resolve().parents[2] / "apps"
    writes = re.compile(r"MakerspaceMembership(\.\w+)?\.(objects\.)?(create|get_or_create|update_or_create)\(")
    found = {path.relative_to(apps).as_posix() for path in apps.rglob("*.py")
             if "migrations" not in path.parts and writes.search(path.read_text(encoding="utf-8"))}
    assert found == {
        "makerspaces/membership_activation.py",
        "admin_api/services_staff.py",  # a brand-new staff account with a staff role
        "makerspaces/import_adoption.py",  # a restored dump, not somebody joining
        "operations/management/commands/seed_e2e.py",  # test data
    }
