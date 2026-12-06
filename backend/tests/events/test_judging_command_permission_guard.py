"""Guard (decision 1169/1195): a judging write view must name its pre-authorization.

`PrivateView.command_permission` (apps/events/judging/api_common.py) defaults to SKIP. SKIP is opt-in by accident: a new
staff write view that forgets to set it validates the Idempotency-Key and the body BEFORE it authorizes, so a caller with
no standing learns "your body is invalid" instead of 403/404. Every `PrivateView` subclass with a write method must set
`command_permission` to `None` (Event Manager), an event permission string, or `MONEY`, unless it is listed below with
the reason its authorization lives elsewhere.
"""
from importlib import import_module

from apps.events.judging.api_common import SKIP, PrivateView

WRITE_METHODS = ("post", "put", "patch", "delete")
MEMBER = "member route: authorizes through MemberView.event (active member + own makerspace + own row), not an event grant"
ALLOWED_SKIP = {
    "apps.events.judging.views_peoples_choice.MemberPeoplesChoiceVote": MEMBER,
    "apps.events.judging.views_prize.MemberPrizeSplit": MEMBER,
    "apps.events.judging.views_prize.MemberShareConfirm": MEMBER,
    "apps.events.judging.views_prize.MemberShareDecline": MEMBER + " (shares MemberShareConfirm.post)",
    "apps.events.judging.views_prize.MemberPrizeClaim": MEMBER,
    "apps.events.judging.views_prize.MemberPrizeClaimRemove": MEMBER,
    "apps.events.judging.views_sponsors.ResumeConsents": MEMBER,
    "apps.events.judging.views_sponsors.ResumeConsentRevoke": MEMBER,
    "apps.events.submissions.gallery_views.GalleryConsentGrant": MEMBER,
    "apps.events.submissions.gallery_views.GalleryConsentWithdraw": MEMBER,
}
# PrizeClaimReveal (staff finance route) keeps SKIP: `prize_claims.reveal` itself authorizes (active member, then
# `event_for_money`) BEFORE it validates the body; proved by tests/events/test_prize_reveal_authorizes_first_regev.py.
ALLOWED_SKIP["apps.events.judging.views_prize.PrizeClaimReveal"] = (
    "staff finance route: authorization lives in prize_claims.reveal ahead of validation (REGRESS-EVT, rule 243)")


def _all_subclasses(base):
    seen, stack = [], list(base.__subclasses__())
    while stack:
        cls = stack.pop()
        if cls not in seen:
            seen.append(cls)
            stack.extend(cls.__subclasses__())
    return seen


def _judging_write_views():
    import_module("config.urls")  # importing the URLconf imports every view module, so every subclass exists
    views = {}
    for cls in _all_subclasses(PrivateView):
        if cls.__module__ == "apps.events.judging.api_common":
            continue
        if any(callable(getattr(cls, method, None)) for method in WRITE_METHODS):
            views[f"{cls.__module__}.{cls.__qualname__}"] = cls
    return views


def test_enumeration_finds_the_judging_write_views():
    views = _judging_write_views()
    assert len(views) >= 50
    assert "apps.events.judging.views_results.ResultsPublish" in views
    assert "apps.events.judging.views_scoring.AssignmentScore" in views


def test_every_judging_write_view_names_its_pre_authorization_or_is_allowlisted():
    unlisted = sorted(name for name, cls in _judging_write_views().items()
                      if cls.command_permission is SKIP and name not in ALLOWED_SKIP)
    assert unlisted == [], (
        "Judging write views keep the default command_permission = SKIP, so they validate before they authorize. "
        "Set command_permission (None, an event permission, or MONEY) or add a reviewed ALLOWED_SKIP entry: "
        f"{unlisted}")


def test_allowlist_has_no_stale_or_pointless_entries():
    views = _judging_write_views()
    stale = sorted(name for name in ALLOWED_SKIP if name not in views)
    pointless = sorted(name for name in ALLOWED_SKIP if name in views and views[name].command_permission is not SKIP)
    assert (stale, pointless) == ([], [])
    assert all(reason for reason in ALLOWED_SKIP.values())
