"""Round 14 lane B verdict kind for the D07 role census: `gated_reach` (decision 1069).

`("gated_reach", ("base:<a>", ..., "area:<b>", ...))`: the route has a REQUIRED action gate (every `base:` action, the 403 of
decision 593 when missing) and then an object/area reach (ANY `area:` action). A role holding every base action but no area
action does not see the object: 404 (decision 230(d) / INVARIANTS "Refusal status codes"). It differs from lane A's
`area_object`, whose base set is an any-of: here the request's source action must be held first (a booking context hangs off a
hardware request that needs `accept_request` or `issue_direct_loan`), and only then does the booking reach decide 404.

Runtime proof: the control must have PASSED every base action and one area action (recorded can() / scope lookups).
"""
GATED_REACH = "gated_reach"
R14B_KINDS = frozenset({GATED_REACH})


def split(actions):
    names = set(actions)
    return (frozenset(n[5:] for n in names if n.startswith("base:")), frozenset(n[5:] for n in names if n.startswith("area:")))


def satisfied(clause, observed):
    from tests.census.adapters.d07_kinds_r13 import ACTION_LOGS
    base, area = split(clause[1])
    passed = lambda action: any(kind in ACTION_LOGS and action in members for kind, members in observed)  # noqa: E731
    return all(passed(a) for a in base) and any(passed(a) for a in area)


def verdict(clauses, slug, held):
    mine = [actions for kind, actions in clauses if kind == GATED_REACH]
    if not mine:
        return None
    for actions in mine:
        base, area = split(actions)
        if not held or not base <= set(held):
            return "refused"
        if not area & set(held):
            return "hidden"
    return "admitted"
