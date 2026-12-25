"""unit-scope-2 round 4 F1: which applications staff can approve. The real functions run, without a database."""
from contextlib import nullcontext
from types import SimpleNamespace as NS

import pytest

from apps.makerspaces import membership_admission as admission
from apps.makerspaces import membership_admission_settings as rules
from apps.makerspaces import membership_legacy
from apps.makerspaces import views_membership_invitations as offers
from apps.makerspaces.membership_admission_settings import AdmissionError
from apps.makerspaces.models import Makerspace, MakerspaceMembership, MembershipRequest

MODES = ["open", "approval", "invite_only", "vouch"]


class _Rows(list):
    """Just enough of a manager: every filter keeps the rows it was given."""

    def _same(self, *_args, **_kwargs):
        return self

    filter = only = select_for_update = _same

    def get(self, **_kwargs):
        return self[0]

    def values_list(self, name, flat):
        return [getattr(row, name) for row in self]


@pytest.fixture
def approve(monkeypatch):
    space, calls = Makerspace(pk=1), []

    def run(join_mode, **fields):
        policy = NS(configured=True, join_mode=join_mode, default_plan=None)
        row = MembershipRequest(pk=5, makerspace=space, **fields)
        monkeypatch.setattr(admission, "transaction", NS(atomic=nullcontext))
        monkeypatch.setattr(admission, "MembershipRequest", NS(objects=_Rows([row])))
        monkeypatch.setattr("apps.tenant_migration.gate_runtime.assert_write_allowed", lambda pk: None)
        monkeypatch.setattr(admission, "lock_makerspace", lambda pk, role: space)
        monkeypatch.setattr(admission, "lock_obligation_owner", lambda user: user)
        monkeypatch.setattr(admission.rbac, "can", lambda *args: True)
        monkeypatch.setattr(admission, "_is_member_outside", lambda *args: False)
        for name in ("require_request_in_scope", "require_module_for_request"):
            monkeypatch.setattr(admission, name, lambda *args, **kwargs: None)
        for module in (admission, rules):
            monkeypatch.setattr(module, "settings_for", lambda makerspace: policy)
        monkeypatch.setattr(rules, "module_enabled", lambda *args: True)
        monkeypatch.setattr(membership_legacy, "legacy_approve_request",
                            lambda actor, item, role, plan: calls.append(item) or "approved")
        return admission.approve_request(NS(pk=2), row, NS(granted_actions=[]))
    run.calls = calls
    return run


@pytest.mark.parametrize("join_mode", MODES)
@pytest.mark.parametrize("start", [
    {"kind": "invite"},  # an accepted import, or an invitation accepted before the rules were saved
    {"kind": "invite", "auto_activate_on_claim": True},  # the same for a referral
    {"kind": "request"},  # an own request from before the rules
])
def test_an_accepted_application_without_a_form_can_be_approved(approve, start, join_mode):
    assert approve(join_mode, state="requested", **start) == "approved" and len(approve.calls) == 1


@pytest.mark.parametrize("join_mode", MODES)
@pytest.mark.parametrize("state", ["invited", "revoked", "expired"])
def test_an_invitation_its_owner_did_not_accept_stays_refused(approve, state, join_mode):
    with pytest.raises(AdmissionError) as refused:
        approve(join_mode, kind="invite", state=state)
    assert refused.value.detail["code"] == "membership_invitation_unclaimed" and not approve.calls


def test_a_closed_space_still_admits_nobody(approve):
    with pytest.raises(AdmissionError) as refused:
        approve("closed", kind="invite", state="requested")
    assert refused.value.detail["code"] == "membership_closed" and not approve.calls


@pytest.mark.parametrize(("referral", "imported", "ended_by", "told"), [
    (False, True, None, True), (False, True, 9, False), (False, True, 3, True),
    (True, False, None, True), (True, False, 9, False), (False, False, None, False),
])
def test_the_invitation_says_whether_staff_decide(monkeypatch, referral, imported, ended_by, told):
    space = Makerspace(pk=1, slug="lab", name="Lab")
    row = MembershipRequest(pk=5, makerspace=space, kind="invite", state="invited", auto_activate_on_claim=referral)
    ended = [MakerspaceMembership(makerspace=space, user_id=3, status="revoked", revoked_by_id=ended_by)]
    monkeypatch.setattr(offers, "active_user", lambda user: True)
    monkeypatch.setattr(offers, "module_enabled", lambda *args: True)
    monkeypatch.setattr(offers, "_claimable_invitations", lambda user: [row])
    monkeypatch.setattr(offers, "ImportedMember", NS(
        objects=_Rows([NS(invitation_id=5)] if imported else []), Status=offers.ImportedMember.Status))
    monkeypatch.setattr(offers, "MakerspaceMembership", NS(objects=_Rows(ended if ended_by else [])))
    answer = offers.InvitationDiscoveryView().get(NS(user=NS(pk=3)))
    assert [item["auto_activates"] for item in answer.data["invitations"]] == [told]
