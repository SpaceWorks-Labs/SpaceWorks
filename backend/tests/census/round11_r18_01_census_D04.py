"""Round 18 shard 01 (decisions 627, 760): groupings smart groups + the eligibility policy, in a New York space.

Decision 627 (tenant days are LOCAL days) defects found and fixed in product code, proven here at the boundaries:
* ``smart_facts.date_window`` / ``smart.*``  the ``joined`` / ``expires`` ``before`` / ``after`` leaves compared against 00:00 UTC of the ISO date; they now use the
  SPACE's local calendar day (a ``space`` argument; ``None`` keeps the UTC day).  ``within_*_days`` stay ELAPSED rolling windows (``now -/+ N * 24 h``) by design.
* ``smart.facts_for`` / ``smart._python_ids`` / ``eligibility._modifiers``  the member's AGE was computed from ``now.date()`` (the UTC date); it is now the space-local date,
  so a birthday is reached at local midnight.

Every probe uses ``start-1us`` / ``start`` (local midnight of the scenario day) and ``end-1us`` / ``end`` (the next one); the evaluator and the queryset compiler are asserted to AGREE.
"""
from datetime import datetime, timezone as dt_timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r18_world_census_D04 import (AGE, DAY, EDGE, born_on, day_of, member_world, probes, set_joined, set_term_end,
                                                       smart_group)
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import key

_G = "groupings."


def date_window(invoke, case, patch):
    from apps.groupings import smart_facts
    start, end = case.bounds
    space, day, now = case.space(), day_of(case).isoformat(), case.now
    assert invoke("before", day, now, space) == (None, start - EDGE), case.name
    assert invoke("after", day, now, space) == (end, None), case.name
    utc_day = datetime(day_of(case).year, day_of(case).month, day_of(case).day, tzinfo=dt_timezone.utc)
    assert invoke("before", day, now, None) == (None, utc_day - EDGE), case.name  # no space: the UTC day (callers without a tenant)
    assert invoke("after", day, now) == (utc_day + DAY, None), case.name
    assert invoke("within_last_days", 3, now, space) == (now - 3 * DAY, now), case.name
    assert invoke("within_next_days", 3, now, space) == (now, now + 3 * DAY), case.name
    for at, joined_before, joined_after in ((start - EDGE, True, False), (start, False, False), (end - EDGE, False, False), (end, False, True)):
        assert smart_facts.match_date(at, "before", day, now, space) is joined_before, (case.name, at)
        assert smart_facts.match_date(at, "after", day, now, space) is joined_after, (case.name, at)


def _date_leaf_world(case, patch):
    w = member_world(case)
    start, end, _ = probes(case)
    return w, start, end, day_of(case).isoformat()


def day_bounds(invoke, case, patch):
    start, end = case.bounds
    day = day_of(case)
    assert invoke(day.isoformat(), case.space()) == (start, end), case.name  # the space's local day: 23 h / 25 h on a DST day
    utc = datetime(day.year, day.month, day.day, tzinfo=dt_timezone.utc)
    assert invoke(day.isoformat()) == (utc, utc + DAY), case.name  # no space: the UTC day (callers without a tenant)


def smart_dates(invoke_evaluate, invoke_queryset):
    """One persisted membership; the ``joined`` / ``expires`` date leaves at both local-midnight edges, the evaluator and the queryset agreeing."""
    def run(case, patch):
        w, start, end, day = _date_leaf_world(case, patch)
        now = case.now
        for field, setter in (("joined", set_joined), ("expires", set_term_end)):
            for op, edges in (("before", ((start - EDGE, True), (start, False))), ("after", ((end - EDGE, False), (end, True)))):
                for stored, want in edges:
                    setter(w, stored)
                    group = smart_group(w, {"field": field, "op": op, "value": day})
                    got_eval = invoke_evaluate(group, w.membership, now)
                    got_set = invoke_queryset(group, w.space, now)
                    assert got_eval is want and (w.membership.pk in got_set) is want, (case.name, field, op, stored, got_eval, got_set)
    return run


def _evaluate(function):
    return lambda group, membership, now: function(group, membership, now) is True


def _queryset(function):
    return lambda group, space, now: set(function(group, space, now=now).values_list("pk", flat=True))


def smart_age(case, patch, evaluate=None, queryset=None, facts=None, python_ids=None):
    """Turns ``AGE`` exactly on the scenario's local day: ``now = start - 1us`` is still the day before locally (age AGE-1), ``now = start`` is the birthday."""
    w = member_world(case)
    start, end, _ = probes(case)
    born_on(w, day_of(case))
    leaf = {"field": "age", "op": "gte", "value": AGE}
    for at, want in ((start - EDGE, False), (start, True), (end - EDGE, True)):
        group = smart_group(w, leaf)
        if evaluate:
            assert (evaluate(group, w.membership, at) is True) is want, (case.name, at, "evaluate")
        if queryset:
            assert (w.membership.pk in set(queryset(group, w.space, now=at).values_list("pk", flat=True))) is want, (case.name, at, "queryset")
        if facts:
            # Age and answers are decrypted only when a leaf asks for them.
            assert facts(w.membership, at).private_facts()[1] == (AGE if want else AGE - 1), (case.name, at, "facts_for")
        if python_ids:
            from apps.makerspaces.models import MakerspaceMembership
            base = MakerspaceMembership.objects.filter(pk=w.membership.pk)
            assert (w.membership.pk in python_ids(leaf, w.space, base, at, {})) is want, (case.name, at, "_python_ids")


def _eval_case(name):
    def run(case, patch):
        from apps.groupings import smart
        target = getattr(smart, name)
        if name == "evaluate":
            smart_dates(_evaluate(target), _queryset(smart.smart_group_queryset))(case, patch)
            smart_age(case, patch, evaluate=target)
        elif name == "smart_group_queryset":
            smart_dates(_evaluate(smart.evaluate), _queryset(target))(case, patch)
            smart_age(case, patch, queryset=target)
        elif name == "facts_for":
            smart_age(case, patch, facts=target)
        else:
            smart_age(case, patch, python_ids=target)
    return run


def _rule_world(case, patch):
    w = member_world(case)
    born_on(w, day_of(case))
    return w


def eligibility_evaluate(invoke, case, patch):
    """``min_age`` flips at local midnight; the member-first window admits a non-member only up to ``now + days`` (STRICT ``>``, elapsed days)."""
    w = _rule_world(case, patch)
    start, _, _ = probes(case)
    rule = {"audience": "members", "min_age": AGE}
    for at, code in ((start - EDGE, "below_minimum_age"), (start, "")):
        freeze(patch, at)
        decision = invoke(w.member, w.space, rule)
        assert decision.code == code and bool(decision) is (code == ""), (case.name, at, decision)
    window = {"audience": "public", "member_priority_days": 2}
    for starts, code in ((start + 2 * DAY, ""), (start + 2 * DAY + EDGE, "member_priority_window")):
        freeze(patch, start)
        decision = invoke(None, w.space, window, {"starts_at": starts})
        assert decision.code == code, (case.name, starts, decision)
        assert bool(invoke(w.member, w.space, window, {"starts_at": starts})) is True, (case.name, "members are never held back")


def eligibility_modifiers(invoke, case, patch):
    w = _rule_world(case, patch)
    start, _, _ = probes(case)
    for at, code in ((start - EDGE, "below_minimum_age"), (start, None)):
        freeze(patch, at)
        assert invoke(w.member, w.space, {"audience": "members", "min_age": AGE}, {}) == code, (case.name, at)


class _AgeValue(int):
    """An age limit that also lists as itself: ``_match_facts`` keys its request cache on ``tuple(value)``."""

    def __iter__(self):
        yield int(self)


def eligibility_match_facts(invoke, case, patch):
    w = _rule_world(case, patch)
    start, _, _ = probes(case)
    for at, want in ((start - EDGE, False), (start, True)):
        freeze(patch, at)
        assert bool(invoke(w.membership, w.space, {"field": "age", "op": "gte", "value": _AgeValue(AGE)})) is want, (case.name, at)


def eligibility_certified(invoke, case, patch):
    """A certification holds while ``expires_at > now`` (STRICT) and it is unrevoked; the instant is absolute (no calendar)."""
    from apps.machines.models_certifications import CertificationGrant, CertificationType
    w = member_world(case)
    _, end, _ = probes(case)
    ctx = {type(w.space): w.space}
    from apps.machines.models_catalog import MachineType
    ctx = {**ctx, type(w.world.actor): w.world.actor}
    kind = fill(CertificationType, ctx, makerspace=w.space, machine_type=fill(MachineType, ctx, makerspace=w.space))
    grant = fill(CertificationGrant, ctx, membership=w.membership, certification_type=kind, expires_at=end)
    rule = {"certification_type_ids": [kind.pk]}
    for at, want in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        freeze(patch, at)
        assert invoke(w.membership, rule) is want, (case.name, at)
    CertificationGrant.objects.filter(pk=grant.pk).update(expires_at=None, revoked_at=end)
    freeze(patch, end - EDGE)
    assert invoke(w.membership, rule) is False, case.name


def _ek(name):
    return key(_G + "eligibility", name)


def _sk(name):
    return key(_G + "smart", name)


CASES = {
    key(_G + "smart_facts", "date_window"): callable_case(key(_G + "smart_facts", "date_window"), date_window),
    key(_G + "smart_facts", "day_bounds"): callable_case(key(_G + "smart_facts", "day_bounds"), day_bounds),
    _sk("evaluate"): lambda case, patch: _eval_case("evaluate")(case, patch),
    _sk("smart_group_queryset"): lambda case, patch: _eval_case("smart_group_queryset")(case, patch),
    _sk("facts_for"): lambda case, patch: _eval_case("facts_for")(case, patch),
    _sk("_python_ids"): lambda case, patch: _eval_case("_python_ids")(case, patch),
    _ek("evaluate"): callable_case(_ek("evaluate"), eligibility_evaluate),
    _ek("_modifiers"): callable_case(_ek("_modifiers"), eligibility_modifiers),
    _ek("_match_facts"): callable_case(_ek("_match_facts"), eligibility_match_facts),
    _ek("_certified"): callable_case(_ek("_certified"), eligibility_certified),
}
DATABASE_CASES = {name for name in CASES if not name.startswith("apps/groupings/smart_facts.py")}


# The function no longer reads a clock, so its key is not a registry case; the proof still runs
# (test_moved_time_rules_de_census_D04).
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/groupings/smart.py::facts_for",  # the age rule is in facts_for.private_facts
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
