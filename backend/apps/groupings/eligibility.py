"""Decision 977: the one eligibility policy every area asks ("Who can use this?").

Public API (other lanes call these; nothing else decides audience):

* `evaluate(actor, space, rule, subject=None) -> Decision` -- pure check of one rule, no row lookup.
* `resolve_rule(space, area, item_key="")` -- the item override, else the area default, else None.
* `check(actor, space, area, item_key="", subject=None) -> Decision` -- resolve + evaluate. No rule stored means
  allowed: the area keeps its legacy gate, so an upgrade changes nothing until a manager sets a rule.
* `require(...)` -- `check` that raises a 403 `eligibility_refused` carrying the reason `code` the UI shows.

`subject` is an optional dict: `starts_at` (datetime, for the member-first window), `invited` (bool, the caller's own
invite/link proof), `purpose` (a `minors_guard` purpose for the guardian-consent modifier). The audience tests use
the same facts as smart groups (`smart.facts_for` / `smart._match`) and the organisation authority helpers, so
"member", "plan" and "same organisation" mean here exactly what they mean there.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import timedelta

from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied

REASONS = {
    "sign_in_required": "Sign in to continue.",
    "members_only": "This is for members of this space.",
    "plan_required": "This is for members on a specific plan.",
    "unit_required": "This is for members of a specific unit.",
    "group_required": "This is for a specific group of members.",
    "organisation_required": "This is for members of a partner organisation.",
    "certification_required": "You need the required certification first.",
    "staff_only": "This is for staff only.",
    "invite_required": "You need an invitation for this.",
    "below_minimum_age": "You are below the minimum age for this.",
    "age_unknown": "We need your date of birth to check the minimum age.",
    "guardian_consent_required": "A guardian's consent is needed first.",
    "not_in_good_standing": "Your account is not in good standing.",
    "member_priority_window": "Only members can take part this far ahead.",
}


@dataclass(frozen=True)
class Decision:
    allowed: bool
    code: str = ""
    reason: str = ""

    def __bool__(self):
        return self.allowed


ALLOWED = Decision(True)


def _deny(code):
    return Decision(False, code, gettext(REASONS[code]))


def _signed_in(actor):
    return bool(actor and getattr(actor, "is_authenticated", False) and actor.pk and actor.is_active)


# Per-call memo for the actor's own facts, so a listing that evaluates many item overrides (`denied_item_ids`) asks
# "is this actor a member / staff?" once, not once per override. Off (None) for every single check.
_memo = ContextVar("eligibility_memo", default=None)


@contextmanager
def _memoised():
    token = _memo.set({})
    try:
        yield
    finally:
        _memo.reset(token)


def _remember(key, compute):
    cache = _memo.get()
    if cache is None:
        return compute()
    if key not in cache:
        cache[key] = compute()
    return cache[key]


def _membership(actor, space):
    from apps.makerspaces.models import MakerspaceMembership
    return _remember(("membership", actor.pk, space.pk), lambda: MakerspaceMembership.objects.filter(
        user=actor, makerspace=space, status="active").first())


def _is_staff(actor, space):
    from apps.accounts import rbac
    return _remember(("staff", actor.pk, space.pk), lambda: bool(rbac.effective_actions(actor, space.pk)))


def _organisation_ok(actor, space, rule):
    from apps.accounts.models import User
    from apps.organizations.audience import eligible_accounts
    from apps.organizations.models import OrganizationMakerspace
    configured = tuple(rule.get("organisation_ids") or ())

    def check_links():
        links = OrganizationMakerspace.objects.filter(makerspace=space)
        links = links.filter(organization_id__in=configured) if configured else links.filter(relationship="owner")
        organization_ids = set(links.values_list("organization_id", flat=True))
        return eligible_accounts(organization_ids, User.objects.filter(pk=actor.pk)).exists()

    return _remember(("org", actor.pk, space.pk, configured), check_links)


def _certified(membership, rule):
    from apps.machines.models_certifications import CertificationGrant
    now = timezone.now()
    held = CertificationGrant.objects.filter(
        membership=membership, certification_type_id__in=rule.get("certification_type_ids") or [])
    return any(grant.is_active(now) for grant in held)


def _facts(membership, now):
    from apps.groupings import smart

    return _remember(("facts", membership.pk), lambda: smart.facts_for(membership, now))


def _match_facts(membership, space, node):
    from apps.groupings import smart
    now = timezone.now()
    key = ("match", membership.pk, node["field"], tuple(node["value"]))
    return _remember(key, lambda: smart._match(node, _facts(membership, now), space, now))


def _audience(actor, space, rule):
    audience = rule["audience"]
    if audience == "public":
        return None
    if not _signed_in(actor):
        return "sign_in_required"
    if audience == "signed_in":
        return None
    if audience == "staff":
        return None if _is_staff(actor, space) else "staff_only"
    membership = _membership(actor, space)
    if audience == "organisation":
        return None if _organisation_ok(actor, space, rule) else "organisation_required"
    if audience == "invite":
        return None  # the caller's `invited` proof is checked in evaluate
    if membership is None:
        return "members_only"
    if audience == "members":
        return None
    if audience == "plans":
        node = {"field": "plan", "op": "in", "value": rule["plan_ids"]}
        return None if _match_facts(membership, space, node) else "plan_required"
    if audience == "units":
        node = {"field": "unit", "op": "in", "value": rule["unit_ids"]}
        return None if _match_facts(membership, space, node) else "unit_required"
    if audience == "smart_group":
        from apps.groupings.models import SmartGroup
        group_id = rule.get("smart_group_id")
        group = _remember(("group", space.pk, group_id), lambda: SmartGroup.objects.filter(
            pk=group_id, makerspace=space, archived_at__isnull=True).first())
        if group is None:
            return "group_required"  # a deleted or archived group admits nobody: fail closed
        from apps.groupings.smart import evaluate as smart_evaluate
        now = timezone.now()
        matches = _remember(("smart_group", membership.pk, group.pk),
                            lambda: smart_evaluate(group, membership, now, facts=_facts(membership, now)))
        return None if matches else "group_required"
    if audience == "certified_for":
        return None if _certified(membership, rule) else "certification_required"
    return "members_only"  # unreachable for a validated rule; unknown audience fails closed


def _modifiers(actor, space, rule, subject):
    # Good standing is a membership fact: it is judged only for actors who hold a membership here. A partner-
    # organisation account without one is judged by the organisation rule alone (REVIEW-984).
    if rule.get("good_standing") and (not _signed_in(actor) or actor.access_status != "active"
                                      or (rule["audience"] not in ("public", "signed_in", "staff", "invite",
                                                                   "organisation")
                                          and _membership(actor, space) is None)):
        return "not_in_good_standing"
    if rule.get("min_age"):
        if not _signed_in(actor):
            return "sign_in_required"
        membership = _membership(actor, space)
        if membership is None:
            return "age_unknown"
        from apps.groupings import smart_facts
        from apps.makerspaces.local_time import to_local
        age = smart_facts.answer_and_age_facts(
            space, [(membership.pk, actor.pk)], to_local(space, timezone.now()).date()).get(membership.pk, ({}, None))[1]
        if age is None:
            return "age_unknown"
        if age < rule["min_age"]:
            return "below_minimum_age"
    if rule.get("guardian_consent") and _signed_in(actor):
        from apps.makerspaces.minors_guard import evaluate as minor_evaluate
        if minor_evaluate(actor, space, (subject or {}).get("purpose", "membership")) is not None:
            return "guardian_consent_required"
    return None


def evaluate(actor, space, rule, subject=None):
    subject = subject or {}
    if not rule:
        return ALLOWED
    days = rule.get("member_priority_days")
    if days is not None and subject.get("starts_at") is not None:
        member = _signed_in(actor) and _membership(actor, space) is not None
        if not member and subject["starts_at"] > timezone.now() + timedelta(days=days):
            return _deny("member_priority_window")
    code = _audience(actor, space, rule)
    if code is None and rule["audience"] == "invite" and not subject.get("invited"):
        code = "invite_required" if _signed_in(actor) else "sign_in_required"
    code = code or _modifiers(actor, space, rule, subject)
    return _deny(code) if code else ALLOWED


def resolve_rule(space, area, item_key=""):
    from apps.groupings.models_eligibility import EligibilityPolicy
    rows = {row.item_key: row.rule for row in EligibilityPolicy.objects.filter(
        makerspace=space, area=area, item_key__in={"", item_key})}
    return (rows.get(item_key) if item_key else None) or rows.get("") or None


def check(actor, space, area, item_key="", subject=None):
    return evaluate(actor, space, resolve_rule(space, area, item_key), subject)


class EligibilityRefused(PermissionDenied):
    default_code = "eligibility_refused"

    def __init__(self, decision):
        super().__init__({"detail": decision.reason, "code": decision.code, "reason_code": decision.code})


def require(actor, space, area, item_key="", subject=None):
    decision = check(actor, space, area, item_key, subject)
    if not decision:
        raise EligibilityRefused(decision)
    return decision


def denied_item_ids(actor, space, area):
    """Ids of items whose own override refuses `actor` (for listings that hide instead of refuse)."""
    from apps.groupings.models_eligibility import EligibilityPolicy
    out = []
    # One query for every override; the actor's own facts are resolved once for the whole list.
    rows = list(EligibilityPolicy.objects.filter(makerspace=space, area=area).exclude(item_key=""))
    with _memoised():
        for row in rows:
            if not evaluate(actor, space, row.rule):
                out.append(int(row.item_key.partition(":")[2]))
    return out
