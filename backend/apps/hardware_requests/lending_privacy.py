"""Who is told WHY a borrower cannot borrow.

Membership state, the rules for minors, eligibility and a restriction are personal: only someone who may manage
members is told which one it is. Everybody else gets one neutral sentence and the same code, on the request list,
the issue and handout calls, the kiosk and the replay. Audit and stored replay codes keep the exact rule. What the
handover staff act on themselves (waiver, check-in, deposit, archived item) is not hidden.
"""
from contextlib import contextmanager

from django.utils.translation import gettext
from rest_framework.exceptions import APIException

from apps.accounts import rbac
from apps.groupings.eligibility import EligibilityRefused
from apps.hardware_requests.workflow_errors import RequesterBlocked
from apps.makerspaces.community_policy import CommunityError
from apps.presence.guard import MemberPresenceRequired

LENDING_RULES = "lending_rules"
PRIVATE_REASONS = frozenset({"membership_required", "membership_paused", "term_lapsed", "minor_rules",
                             "not_eligible", "borrower_blocked"})
PRIVATE_REPLAY_CODES = frozenset({"membership_required", "eligibility_refused", "minor_refused", "requester_blocked"})


def neutral_sentence():
    return gettext("The borrower doesn't meet the lending rules. Someone who manages members can check.")


class LendingRulesNotMet(APIException):
    status_code = 403
    default_code = LENDING_RULES

    def __init__(self):
        super().__init__({"code": LENDING_RULES, "detail": neutral_sentence()})


def may_see_rules(viewer, makerspace_id):
    return viewer is not None and rbac.can(viewer, rbac.Action.MANAGE_MEMBERS, makerspace_id)


def reason_for(viewer, makerspace_id, reason):
    return reason if reason not in PRIVATE_REASONS or may_see_rules(viewer, makerspace_id) else LENDING_RULES


def _about_the_borrower(exc):
    if isinstance(exc, CommunityError):
        return exc.error_code.startswith(("minor_", "guardian_"))
    return True


@contextmanager
def private_refusals(viewer, makerspace_id):
    """Turn a refusal that says something personal about the borrower into the neutral one."""
    try:
        yield
    except (MemberPresenceRequired, EligibilityRefused, RequesterBlocked, CommunityError) as exc:
        if not _about_the_borrower(exc) or may_see_rules(viewer, makerspace_id):
            raise
        raise LendingRulesNotMet() from exc
