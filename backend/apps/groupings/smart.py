"""Decision 960 (item 4): smart groups -- the pure evaluator and the queryset compiler.

Public API (also published for FEAT-RENEWAL eligibility and FEAT-MESSAGING reminder targeting):

* `evaluate(smart_group, membership, now=None) -> bool` -- does this member match? A membership of another space never
  matches (a smart group cannot leave its space).
* `smart_group_queryset(smart_group, makerspace, *, actor=None, action="manage_members", base=None, now=None)`
  -> `MakerspaceMembership` queryset. Starts from the community members of `makerspace` only; when `actor` is given
  the actor's unit + grouping scope is applied first (`member_unit_scope.narrow_memberships`), so a smart group can
  never show a scoped viewer a member they could not already see. `base` lets a caller pass an already-narrowed set.
* `matches_ids(smart_group, makerspace, **same)` -> set of membership ids.

Both paths go through the same leaf matchers (`smart_facts`), and the test suite checks they agree on every field.
"""
from datetime import timezone as dt_timezone
from functools import cache
import logging

from django.db.models import Exists, OuterRef, Q, Subquery
from django.utils import timezone
from django.utils.translation import gettext

from apps.groupings import smart_facts as facts_mod
from apps.groupings.models import MembershipGroupingValue
from apps.groupings.smart_schema import SmartGroupError, validate
from apps.makerspaces.local_time import to_local
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import MemberUnit, MembershipUnit
from apps.makerspaces.models_membership_terms import MembershipTerm

logger = logging.getLogger(__name__)


def _definition(smart_group, space):
    try:
        return validate(smart_group.definition, space)
    except SmartGroupError:
        logger.warning("smart_group_dependency_unavailable", extra={"smart_group_id": smart_group.pk})
        return None


# -- evaluation of one member ----------------------------------------------------------------------------------------

def _latest_term(membership_id):
    return (MembershipTerm.objects.filter(membership_id=membership_id).exclude(status="cancelled")
            .order_by("-ends_at", "-pk").first())


def facts_for(membership, now):
    unit = MembershipUnit.objects.filter(membership=membership).select_related("unit").first()
    term = _latest_term(membership.pk)
    grouping = {row.dimension_id: row.value.path for row in MembershipGroupingValue.objects.filter(
        membership=membership).select_related("value")}
    @cache
    def private_facts():
        return facts_mod.answer_and_age_facts(
            membership.makerspace, [(membership.pk, membership.user_id)],
            to_local(membership.makerspace, now).date()).get(membership.pk, ({}, None))

    return facts_mod.Facts(
        status=membership.status, plan_id=term.plan_id if term else None, ends_at=term.ends_at if term else None,
        created_at=membership.created_at, unit_path=unit.unit.path if unit else None, grouping=grouping,
        membership=membership, private_facts=private_facts)


def _match(node, facts, space, now):
    if "all" in node:
        return all(_match(item, facts, space, now) for item in node["all"])
    if "any" in node:
        return any(_match(item, facts, space, now) for item in node["any"])
    if "not" in node:
        return not _match(node["not"], facts, space, now)
    field, op = node["field"], node["op"]
    from apps.groupings.smart_extra import PREDICATES
    if field in PREDICATES:
        return PREDICATES[field].matches(node, facts.membership, now)
    if field == "status":
        return facts.status in node["value"]
    if field == "plan":
        return facts.plan_id in node["value"]
    if field == "unit":
        paths = list(MemberUnit.objects.filter(makerspace=space, pk__in=node["value"]).values_list("path", flat=True))
        return facts.unit_path is not None and any(path and facts.unit_path.startswith(path) for path in paths)
    if field == "grouping":
        held = facts.grouping.get(node["dimension"])
        if op == "empty":
            return held is None
        from apps.groupings.models import GroupingValue
        paths = list(GroupingValue.objects.filter(makerspace=space, pk__in=node["value"]).values_list("path", flat=True))
        return held is not None and any(path and held.startswith(path) for path in paths)
    if field == "joined":
        return facts_mod.match_date(facts.created_at, op, node["value"], now, space)
    if field == "expires":
        return facts_mod.match_date(facts.ends_at, op, node["value"], now, space)
    answers, age = facts.private_facts() if facts.private_facts else (facts.answers, facts.age)
    if field == "answer":
        return facts_mod.match_answer(answers, node)
    return facts_mod.match_age(age, node)


def evaluate(smart_group, membership, now=None, *, facts=None):
    if membership.makerspace_id != smart_group.makerspace_id:
        return False
    now = now or timezone.now()
    space = membership.makerspace
    definition = _definition(smart_group, space)
    return definition is not None and _match(definition, facts or facts_for(membership, now), space, now)


# -- compilation to a queryset ----------------------------------------------------------------------------------------

def _paths(model, space, ids):
    return [path for path in model.objects.filter(makerspace=space, pk__in=ids).values_list("path", flat=True) if path]


def _unit_q(paths):
    match = Q(pk__in=[])
    for path in paths:
        match |= Q(unit__path__startswith=path)
    return Q(Exists(MembershipUnit.objects.filter(match, membership=OuterRef("pk"))))


MAX_PYTHON_CANDIDATES = 5000


def _python_ids(node, space, base, now, cache):
    """Ids (within `base`) matching an answer / age leaf: those facts live inside encrypted columns.

    Bounded: only the viewer-narrowed candidates are read, never more than `MAX_PYTHON_CANDIDATES`, and the join answers
    are decrypted ONCE per compile however many answer/age leaves the group has (`cache`)."""
    if "pairs" not in cache:
        pairs = list(base.values_list("pk", "user_id")[:MAX_PYTHON_CANDIDATES + 1])
        if len(pairs) > MAX_PYTHON_CANDIDATES:
            raise SmartGroupError(gettext("Too many members to test answers or age at once; narrow the group first."))
        cache["pairs"] = pairs
        cache["loaded"] = facts_mod.answer_and_age_facts(space, pairs, to_local(space, now).date())
    pairs, loaded = cache["pairs"], cache["loaded"]
    test = (lambda row: facts_mod.match_answer(row[0], node)) if node["field"] == "answer" else (
        lambda row: facts_mod.match_age(row[1], node))
    return [pk for pk, _ in pairs if pk in loaded and test(loaded[pk])]


def _term_q(alias, node, now, space):
    low, high = facts_mod.date_window(node["op"], node["value"], now, space)
    query = Q(**{f"{alias}__isnull": False})  # never NULL, so NOT(...) of a member with no term is True
    if low is not None:
        query &= Q(**{f"{alias}__gte": low})
    if high is not None:
        query &= Q(**{f"{alias}__lte": high})
    return query


def _compile(node, space, base, now, cache):
    if "all" in node:
        query = Q(pk__isnull=False)  # an empty "all" is TRUE, so NOT(all: []) is nobody
        for item in node["all"]:
            query &= _compile(item, space, base, now, cache)
        return query
    if "any" in node:
        query = Q(pk__in=[])
        for item in node["any"]:
            query |= _compile(item, space, base, now, cache)
        return query
    if "not" in node:
        return ~_compile(node["not"], space, base, now, cache)
    field, op = node["field"], node["op"]
    from apps.groupings.smart_extra import PREDICATES
    if field in PREDICATES:
        return PREDICATES[field].compile(node, space, base, now, cache)
    if field == "status":
        return Q(status__in=node["value"])
    if field == "plan":
        return Q(_sg_plan__isnull=False) & Q(_sg_plan__in=node["value"])  # NULL-safe under NOT
    if field == "unit":
        return _unit_q(_paths(MemberUnit, space, node["value"]))
    if field == "grouping":
        rows = MembershipGroupingValue.objects.filter(membership=OuterRef("pk"), dimension_id=node["dimension"])
        if op == "empty":
            return ~Q(Exists(rows))
        from apps.groupings.models import GroupingValue
        paths = _paths(GroupingValue, space, node["value"])
        match = Q(pk__in=[])
        for path in paths:
            match |= Q(value__path__startswith=path)
        return Q(Exists(rows.filter(match)))
    if field == "joined":
        low, high = facts_mod.date_window(op, node["value"], now, space)
        query = Q()
        if low is not None:
            query &= Q(created_at__gte=low)
        if high is not None:
            query &= Q(created_at__lte=high)
        return query
    if field == "expires":
        return _term_q("_sg_ends", node, now, space)
    return Q(pk__in=_python_ids(node, space, base, now, cache))


def smart_group_queryset(smart_group, makerspace, *, actor=None, action="manage_members", base=None, now=None):
    if smart_group.makerspace_id != makerspace.pk:
        raise SmartGroupError(gettext("This smart group belongs to another makerspace."))
    now = (now or timezone.now()).astimezone(dt_timezone.utc)
    queryset = base if base is not None else MakerspaceMembership.objects.filter(makerspace=makerspace)
    queryset = queryset.filter(makerspace=makerspace)
    if actor is not None:
        from apps.makerspaces.member_unit_scope import narrow_memberships
        queryset = narrow_memberships(queryset, actor, makerspace.pk, action)
    latest = MembershipTerm.objects.filter(membership=OuterRef("pk")).exclude(status="cancelled").order_by(
        "-ends_at", "-pk")
    queryset = queryset.alias(_sg_plan=Subquery(latest.values("plan_id")[:1]),
                              _sg_ends=Subquery(latest.values("ends_at")[:1]))
    definition = _definition(smart_group, makerspace)
    return queryset.none() if definition is None else queryset.filter(_compile(definition, makerspace, queryset, now, {}))


def matches_ids(smart_group, makerspace, **kwargs):
    return set(smart_group_queryset(smart_group, makerspace, **kwargs).values_list("pk", flat=True))
