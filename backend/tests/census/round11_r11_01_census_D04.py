"""Round 11 round-11 shard 01 (decision 832): machine-session and presence reports - ONE machines world, many rows.

A session counts for the part of it inside the report window ``[start, end)`` (``started_at < end`` and ``ended_at > start``),
and the hour / weekday labels are the space's LOCAL ones. One New York scenario day, four sessions around its two local midnights:

* ``S_d`` runs ``start - 1 h .. start + 1us``  -> inside (a UTC-date rule would put its tail on the previous local day)
* ``S_b`` runs ``end - 1us .. end + 1 h``       -> inside (the head belongs to the day)
* ``S_a`` ends exactly at ``start``             -> outside (``ended_at > start`` is strict)
* ``S_c`` starts exactly at ``end``             -> outside (``started_at < end`` is strict)

``build_machine_sessions`` / ``build_machine_session_flagged`` list exactly ``S_b`` and ``S_d``; ``build_machine_session_utilisation``
counts two sessions on their machine and none on the others; ``build_machine_session_busiest`` buckets the two spans at the LOCAL
hours 23 and 0 of the scenario weekday; ``build_machine_session_idle`` lists exactly the two machines whose only session is
outside. Presence: ``build_presence_activity`` groups ``started_at`` by LOCAL day (``bucketed``) and ``build_presence_top_visitors``
clips the same way.
"""
from datetime import timedelta

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mm_world_census_D04 import clock, machines_world, new_machine, new_member, presence
from tests.census.round11_r10_world_census_D04 import bucketed_case
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _world(case, patch):
    from apps.machines.models import MachineSession
    w = machines_world(case, "r11s")
    start, end = case.bounds
    other = new_machine(w.space, "r11o")[1]
    third = new_machine(w.space, "r11t")[1]

    def session(machine, started, ended):
        return MachineSession.objects.create(
            makerspace=w.space, machine=machine, machine_type=machine.machine_type, member=w.member,
            source=MachineSession.Source.STAFF, started_at=started, ended_at=ended, stop_reason="staff",
            flagged=True, duration_minutes=60, started_by=w.staff)

    rows = {"d": session(w.machine, start - HOUR, start + EDGE), "b": session(w.machine, end - EDGE, end + HOUR),
            "a": session(other, start - HOUR, start), "c": session(third, end, end + HOUR)}
    clock(patch, end + 2 * HOUR)
    return w, rows, (w.machine.pk, other.pk, third.pk), (start, end)


def sessions_listing(invoke, case, patch):
    w, rows, _, window = _world(case, patch)
    got = {row["session_id"] for row in invoke(w.space.pk, actor=w.staff, date_range=window).records}
    assert got == {rows["b"].pk, rows["d"].pk}, case.name


def flagged_listing(invoke, case, patch):
    w, rows, _, window = _world(case, patch)
    got = {row["session_id"] for row in invoke(w.space.pk, actor=w.staff, date_range=window).records}
    assert got == {rows["b"].pk, rows["d"].pk}, case.name


def utilisation(invoke, case, patch):
    w, _, machines, window = _world(case, patch)
    got = {row["machine_id"]: row["sessions"] for row in invoke(w.space.pk, date_range=window).records
           if row["level"] == "machine" and row["machine_id"] in machines}
    assert got == {machines[0]: 2, machines[1]: 0, machines[2]: 0}, (case.name, got)


def busiest(invoke, case, patch):
    w, _, _, window = _world(case, patch)
    got = {(row["weekday"], row["hour"]) for row in invoke(w.space.pk, date_range=window).records if row["sessions"]}
    weekday = WEEKDAYS[case.date.weekday()]
    assert got == {(weekday, 23), (weekday, 0)}, (case.name, got)


def idle(invoke, case, patch):
    w, _, machines, window = _world(case, patch)
    got = {row["machine_id"] for row in invoke(w.space.pk, date_range=window).records} & set(machines)
    assert got == set(machines[1:]), (case.name, got)


def _presence_row(tenant, value):
    member = new_member(tenant.space, "pr")[0]
    return presence(tenant, value, value + HOUR, ended_at=value + 2 * EDGE, account=member)


def top_visitors(invoke, case, patch):
    w = machines_world(case, "r11p")
    start, end = case.bounds
    people = {at: new_member(w.space, "tv")[0] for at in (start - EDGE, start, end - EDGE, end)}
    for at, person in people.items():
        presence(w, at, at + HOUR, ended_at=at + 2 * EDGE, account=person)
    clock(patch, end + 2 * HOUR)
    got = {row["person_id"] for row in invoke(w.space.pk, actor=w.staff, date_range=(start, end)).records}
    assert got == {people[start].pk, people[end - EDGE].pk}, (case.name, got)


_OPS = "operations.reports_machine_sessions"
CASES = {key(_OPS, name): callable_case(key(_OPS, name), exercise) for name, exercise in (
    ("build_machine_sessions", sessions_listing), ("build_machine_session_flagged", flagged_listing),
    ("build_machine_session_utilisation", utilisation), ("build_machine_session_busiest", busiest),
    ("build_machine_session_idle", idle))}
_J = "operations.reports_j_activity"
CASES[key(_J, "build_presence_activity")] = bucketed_case(
    key(_J, "build_presence_activity"), _presence_row,
    lambda result: [(row["period"], row["visits"]) for row in result.records])
CASES[key(_J, "build_presence_top_visitors")] = callable_case(key(_J, "build_presence_top_visitors"), top_visitors)
DATABASE_CASES = set(CASES)
