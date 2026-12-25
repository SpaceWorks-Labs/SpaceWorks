"""COMP-1 (decision 976): staff search sources for organisations, work orders, volunteers, to-buy and donations.

Same rules as `search_sources_more`: every queryset is scoped through rbac, each source sits behind its own action and
module or capability switch, matching uses unencrypted columns only (names, titles, usernames, ids), and counts are bounded
by `limit`. Volunteer rows name a PERSON, so they also pass the member-unit and grouping narrowing (decision 963): a
unit-scoped actor never finds a volunteer outside their scope. A role without the action contributes no hits.
"""

from django.db.models import Q

from apps.accounts import rbac
from apps.makerspaces.platform import feature_enabled

ENTITIES = ("organizations", "work_orders", "volunteers", "to_buy", "donations", "lost_found", "quizzes")


def _number(term):
    digits = term.lstrip("#")
    return int(digits) if digits.isascii() and digits.isdecimal() and len(digits) <= 9 else None


def _add(hits, entity, rows, limit, label, tab, query):
    for row in rows.order_by("pk")[:limit]:
        hits.append({"entity": entity, "id": row.pk, "label": label(row), "tab": tab, "query": query(row)})


def _organizations(hits, actor, space, term, limit):
    from apps.separability.tombstones import app_is_tombstoned
    # The switch for this source is the organisations app itself (it has no per-space module key): a deployment
    # that tombstoned it must not search it (SECURITY-REVIEW-JOIN F-7).
    if app_is_tombstoned("organizations") or not rbac.can(actor, rbac.Action.MANAGE_MAKERSPACE, space.pk):
        return
    from apps.organizations.models import Organization
    rows = Organization.objects.filter(makerspace_links__makerspace=space).filter(
        Q(name__icontains=term) | Q(slug__icontains=term)).distinct()
    _add(hits, "organizations", rows, limit, lambda row: row.name, "organizations", lambda row: {"id": str(row.pk)})


def _work_orders(hits, actor, space, term, limit):
    from apps.maintenance.views_work_orders import visible
    from apps.maintenance.work_order_filters import narrow_orders
    rows = narrow_orders(visible(actor, space), {"q": term})
    _add(hits, "work_orders", rows, limit, lambda row: f"Work order #{row.pk} · {row.title}", "repairs",
         lambda row: {"id": str(row.pk)})


def _volunteers(hits, actor, space, term, limit):
    if not (feature_enabled(space, "membership.volunteer_credit")
            and rbac.can(actor, rbac.Action.MANAGE_MEMBERS, space.pk)):
        return
    from apps.makerspaces.member_unit_scope import narrow_user_queryset
    from apps.makerspaces.models import VolunteerHourEntry
    rows = rbac.scope_by_action(actor, rbac.Action.MANAGE_MEMBERS, VolunteerHourEntry.objects.filter(
        makerspace=space, member__username__icontains=term).select_related("member"), field="makerspace_id")
    rows = narrow_user_queryset(rows, actor, space.pk, "member_id", rbac.Action.MANAGE_MEMBERS)
    _add(hits, "volunteers", rows, limit, lambda row: f"Volunteer hours · {row.member.username}", "members",
         lambda row: {"section": "volunteering", "entry": str(row.pk)})


def _to_buy(hits, actor, space, term, limit):
    from apps.procurement import access
    from apps.procurement.models import ToBuyItem
    if not access.can_use(actor, space.pk):
        return
    match = Q(name__icontains=term)
    number = _number(term)
    if number is not None:
        match |= Q(pk=number)
    rows = access.scope_items(ToBuyItem.objects.all(), actor, space.pk).filter(match)
    _add(hits, "to_buy", rows, limit, lambda row: row.name, "tobuy", lambda row: {"id": str(row.pk)})


def _donations(hits, actor, space, term, limit):
    from apps.payments.donations import gates
    from apps.makerspaces.member_unit_scope import holds_space_wide
    # A gift belongs to no unit: whoever may not open the gift list finds no gift here either (decision 2242).
    if not feature_enabled(space, gates.DONATIONS) or not holds_space_wide(
            actor, space.pk, (rbac.Action.MANAGE_DONATIONS, rbac.Action.VIEW_FINANCE)):
        return
    from apps.payments.donations.models import Donation
    match = Q(campaign__name__icontains=term)
    number = _number(term)
    if number is not None:
        match |= Q(pk=number)
    rows = gates.scoped(actor, Donation, space.pk).select_related("campaign").filter(match)
    _add(hits, "donations", rows, limit,
         lambda row: f"Donation #{row.pk}" + (f" · {row.campaign.name}" if row.campaign_id else ""),
         "donations", lambda row: {"donation": str(row.pk)})


def _lost_found(hits, actor, space, term, limit):
    """Decision 977: found items by description. Needs MANAGE_MEMBERS (the desk's own gate) and the capability on."""
    if not (feature_enabled(space, "membership.lost_found") and rbac.can(actor, rbac.Action.MANAGE_MEMBERS, space.pk)):
        return
    from apps.makerspaces.models import LostFoundItem
    rows = rbac.scope_by_action(actor, rbac.Action.MANAGE_MEMBERS, LostFoundItem.objects.filter(
        makerspace=space, description__icontains=term), field="makerspace_id")
    _add(hits, "lost_found", rows, limit, lambda row: f"Lost and found · {row.description}", "members",
         lambda row: {"section": "lostfound"})


def _quizzes(hits, actor, space, term, limit):
    """Decision 977: tests by title (the test, never an answer or a taker)."""
    if not (feature_enabled(space, "membership.quizzes") and rbac.can(actor, rbac.Action.MANAGE_MEMBERS, space.pk)):
        return
    from apps.forms_quiz.models import Quiz
    rows = rbac.scope_by_action(actor, rbac.Action.MANAGE_MEMBERS, Quiz.objects.filter(
        makerspace=space, title__icontains=term), field="makerspace_id")
    _add(hits, "quizzes", rows, limit, lambda row: f"Test · {row.title}", "members", lambda row: {"section": "tests"})


def r3_hits(actor, space, term, limit):
    hits = []
    _organizations(hits, actor, space, term, limit)
    _work_orders(hits, actor, space, term, limit)  # `visible` applies each subject's own capability switch
    _volunteers(hits, actor, space, term, limit)
    _to_buy(hits, actor, space, term, limit)
    _donations(hits, actor, space, term, limit)
    _lost_found(hits, actor, space, term, limit)
    _quizzes(hits, actor, space, term, limit)
    return hits
