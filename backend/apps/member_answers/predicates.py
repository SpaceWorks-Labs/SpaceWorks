"""The smart-group condition `{"field": "details", "op": "incomplete" | "complete"}` (decision 10).

Registered into `apps.groupings.smart_extra`, so a saved smart group can target "members who still owe us details" (for
a reminder, a renewal rule or an export). The pure evaluator and the queryset compiler share `completeness`, so they
cannot disagree. Dormant while `membership.member_answers` is off: nobody is incomplete.
"""
from django.db.models import Q
from django.utils.translation import gettext

from apps.groupings.smart_extra import Predicate, register
from apps.groupings.smart_schema import SmartGroupError
from apps.member_answers import completeness, store

FIELD = "details"
OPS = ("incomplete", "complete")


def _validate(node, space):
    extra = set(node) - {"field", "op"}
    if extra:
        raise SmartGroupError(gettext("A details condition takes no value."))
    return {}


def _matches(leaf, membership, now):
    incomplete = bool(completeness.incomplete_ids(membership.makerspace, [membership]))
    return incomplete if leaf["op"] == "incomplete" else not incomplete


def _compile(leaf, space, base, now, cache):
    if not store.feature_on(space):
        return Q(pk__in=()) if leaf["op"] == "incomplete" else Q(pk__isnull=False)
    if "details" not in cache:
        rows = list(base[:completeness.MAX_CANDIDATES + 1])
        if len(rows) > completeness.MAX_CANDIDATES:
            raise SmartGroupError(gettext("Too many members to test details at once; narrow the group first."))
        bad = completeness.incomplete_ids(space, rows)
        cache["details"] = (bad, {m.pk for m in rows} - bad)
    bad, good = cache["details"]
    return Q(pk__in=sorted(bad if leaf["op"] == "incomplete" else good))


def register_predicate():
    register(FIELD, Predicate(OPS, _validate, _matches, _compile))
