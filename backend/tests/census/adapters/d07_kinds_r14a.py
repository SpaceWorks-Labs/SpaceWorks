"""Round 14 lane A verdict kind for the D07 role census: `area_object` (decision 1069).

`("area_object", ("base:<a>", ..., "area:<b>", ...))`: the surface is admitted by ANY `base:` action (the role has standing for the
area-scoped surface), and the ONE object is visible to a role holding ANY `area:` action. Decision 230(d) / INVARIANTS "Refusal
status codes": a role without any base action is refused 403 (593); a role that holds a base action but not this object's area
does not see the object, so it is answered 404 (not a 593 defect); a role holding an area action is admitted.

Runtime proof: the control (Space Manager) must have PASSED one `area:` action (a recorded can() or action-scope lookup); the
other roles are proved over HTTP by the matrix.
"""
AREA_OBJECT = "area_object"
R14A_KINDS = frozenset({AREA_OBJECT})


def split(actions):
    names = set(actions)
    return (frozenset(n[5:] for n in names if n.startswith("base:")), frozenset(n[5:] for n in names if n.startswith("area:")))


HIDDEN_AS = "hidden_as:"  # `hidden_as:<status>:<code>` inside an area_object clause: the code a hidden object answers


def hidden_override(clauses, decided):
    """The `(status, code)` a role that holds a base action but not the object's area gets when the route does NOT answer
    404 for it, else None. The batch refund-case decision (`RefundCaseBulkDecideView`) runs the single-row decision per id
    inside `_bulk_row`, which turns every per-row refusal into the all-or-nothing 409 `bulk_failed`; the base-action gate
    (`require_queue`) still answers 403 first, so only the HIDDEN half is overridden."""
    if decided != "hidden":
        return None
    for kind, actions in clauses:
        for name in actions if kind == AREA_OBJECT else ():
            if name.startswith(HIDDEN_AS):
                status, code = name[len(HIDDEN_AS):].split(":", 1)
                return int(status), code
    return None


def satisfied(clause, observed):
    from tests.census.adapters.d07_kinds_r13 import ACTION_LOGS
    _base, area = split(clause[1])
    return any(kind in ACTION_LOGS and members & area for kind, members in observed)


def verdict(clauses, slug, held):
    mine = [actions for kind, actions in clauses if kind == AREA_OBJECT]
    if not mine:
        return None
    for actions in mine:
        base, area = split(actions)
        if not (base | area) & set(held):
            return "refused"
        if not area & set(held):
            return "hidden"
    return "admitted"
