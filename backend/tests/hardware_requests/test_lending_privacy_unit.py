"""Only someone who may manage members is told why a borrower cannot borrow."""
import pytest

from apps.hardware_requests import lending_privacy as privacy
from apps.hardware_requests.issue_block_reasons import ISSUE_BLOCK_REASONS
from apps.makerspaces.community_policy import CommunityError
from apps.presence.guard import MemberPresenceRequired, MembershipPaused, WaiverAcceptanceRequired


def test_personal_reasons_are_one_neutral_code_without_the_right(monkeypatch):
    monkeypatch.setattr(privacy, "may_see_rules", lambda viewer, _: viewer == "manager")
    assert privacy.PRIVATE_REASONS <= set(ISSUE_BLOCK_REASONS)
    for reason in ISSUE_BLOCK_REASONS:
        assert privacy.reason_for("manager", 1, reason) == reason
        expected = "lending_rules" if reason in privacy.PRIVATE_REASONS else reason
        assert privacy.reason_for("handover", 1, reason) == expected
    for acted_on in ("waiver_missing", "not_checked_in", "deposit_due", "item_archived"):
        assert privacy.reason_for("handover", 1, acted_on) == acted_on


@pytest.mark.parametrize("refusal", [MemberPresenceRequired(), MembershipPaused(),
                                     CommunityError("minor_not_admitted", "Under age.")])
def test_a_refusal_is_neutral_for_handover_staff_and_exact_for_a_manager(monkeypatch, refusal):
    monkeypatch.setattr(privacy, "may_see_rules", lambda viewer, _: viewer == "manager")
    with pytest.raises(privacy.LendingRulesNotMet) as told:
        with privacy.private_refusals("handover", 1):
            raise refusal
    assert told.value.detail["code"] == "lending_rules"
    with pytest.raises(type(refusal)):
        with privacy.private_refusals("manager", 1):
            raise refusal


def test_what_staff_act_on_is_not_hidden(monkeypatch):
    monkeypatch.setattr(privacy, "may_see_rules", lambda *_: False)
    for refusal in (WaiverAcceptanceRequired(), CommunityError("storage_full", "Full.")):
        with pytest.raises(type(refusal)):
            with privacy.private_refusals("handover", 1):
                raise refusal
