"""The desk handout and the reviewed issue ask the same of the borrower and the items (decision 2401)."""
import inspect
from types import SimpleNamespace

import pytest

from apps.accounts.account_kind_guards import require_member_account
from apps.hardware_requests import borrower_demands, direct_loan_workflow, issue_blocks
from apps.hardware_requests.issue_block_reasons import ISSUE_BLOCK_REASONS
from apps.hardware_requests.replay_failures import mapped_failure

# A demand added to the handout itself, beside the shared two, would not reach the issue.
SHARED = ("admit_handout_borrower", "require_handout_items")
OWN_ROUTES = ("admit_borrower(", "require_loan_eligible(", "require_current_term(", "require_minor_clearance(",
              "require_active_member")


def test_the_handout_asks_only_through_the_shared_two():
    source = inspect.getsource(direct_loan_workflow)
    for name in SHARED:
        assert f"{name}(" in source
    for name in OWN_ROUTES:
        assert name not in source, name


def test_the_issue_asks_both_and_is_on_both_of_its_moments(monkeypatch):
    asked = []
    monkeypatch.setattr(borrower_demands, "require_active_borrower", lambda *_: None)
    monkeypatch.setattr(borrower_demands, "module_enabled", lambda *_: True)
    monkeypatch.setattr(borrower_demands.bridge, "has_event_context", lambda _: False)
    for name in SHARED:
        monkeypatch.setattr(borrower_demands, name, lambda *a, name=name, **k: asked.append(name))
    items = SimpleNamespace(filter=lambda **_: SimpleNamespace(select_related=lambda *_: []))
    request = SimpleNamespace(makerspace=SimpleNamespace(anonymous_requester_id=9), requester=SimpleNamespace(pk=7),
                              anonymous_idempotency_key_fingerprint="", anonymous_payload_fingerprint="", items=items)
    borrower_demands.require_issue_demands(request)
    assert asked == list(SHARED)
    for moment in (issue_blocks.BEFORE_EVIDENCE, issue_blocks.WITH_LOCKS):
        assert issue_blocks.HANDOUT_DEMANDS in moment
    asked.clear()
    request.requester = SimpleNamespace(pk=9)  # a contact borrower has no account to admit
    borrower_demands.require_issue_demands(request)
    assert asked == ["require_handout_items"]


def test_every_refusal_fails_only_its_own_replayed_handover():
    """The kiosk recorded the handover offline: the refusal keeps it for staff and never stops the queue."""
    built = {"CommunityError": ("minor_not_admitted", "x", 403), "GuestPassError": ("guest_pass_no_borrow", "x", 403),
             "EligibilityRefused": (SimpleNamespace(reason="x", code="y"),), "ItemArchived": (["Drill"],),
             "EventOnlyProduct": (["Drill"],)}
    for kind, reason in borrower_demands._REASONS:
        assert reason in ISSUE_BLOCK_REASONS
        if kind is borrower_demands.ItemArchived:
            continue  # no replay reaches it: the desk handout refuses first, a replayed issue records it
        error = kind(*built.get(kind.__name__, ()))
        failure = mapped_failure(error, "reviewed_issue")
        assert failure is not None and failure.code not in {"permission_revoked", "lease_expired", "domain_invalid"}, kind
    with pytest.raises(Exception) as refused:
        require_member_account(SimpleNamespace(account_kind="staff"))
    assert mapped_failure(refused.value, "reviewed_issue").code == "requester_blocked"
    assert len(ISSUE_BLOCK_REASONS) == len(set(ISSUE_BLOCK_REASONS))


def test_a_replayed_offline_handover_records_the_new_rules_and_an_online_one_refuses(monkeypatch):
    from apps.hardware_requests.replayed_issue import collector, replayed_issue
    from apps.presence.guard import WaiverAcceptanceRequired

    monkeypatch.setattr(borrower_demands, "unmet_issue_demands", lambda _: {"membership_paused", "not_eligible"})
    monkeypatch.setattr(borrower_demands.guest_lending, "require_member_waiver", lambda _: None)
    assert collector() is None
    with replayed_issue() as unmet:
        borrower_demands.require_issue_demands(object())
    assert unmet == {"membership_paused", "not_eligible"} and collector() is None

    def waiver(_):
        raise WaiverAcceptanceRequired()

    monkeypatch.setattr(borrower_demands.guest_lending, "require_member_waiver", waiver)
    with replayed_issue(), pytest.raises(WaiverAcceptanceRequired):
        borrower_demands.require_issue_demands(object())
