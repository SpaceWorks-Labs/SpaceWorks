"""Round 14 lane D verdict kind for the D07 role census: `owned`, a route whose subject belongs to ONE actor.

A judge's assignment, a reviewer's panel seat, a saved view and a report schedule are PERSONAL subjects: the census builds
each of them for the control actor (the Space Manager, who owns it), and every other staff role is a stranger to it. No
tenant action names that relation, so `all` / `any` rows cannot say what a stranger gets. `("owned", (<markers>, <actions>...))`:

markers (pseudo-actions, never real grants):
* `any_of`          - the gate is ANY listed action (default: ALL of them);
* `refuse_handout`  - a counter-only role is refused 403 first (`rbac.is_handout_only`, the report catalogue gate);
* `owner_first`     - ownership is decided before any action gate: a stranger is 404 whatever it holds (a saved view or a
                      schedule the stranger cannot reach is simply absent, `get_object_or_404` on the owner's rows);
* `empty_others`    - a stranger that passes the gate reads an EMPTY list (200), not a 404 (a list narrowed to own rows).
* `staff_refusal`   - outside the caller's own panel, staff standing gets 403 before the body is read.
* `reach=<action>`  - rule 1069 for an area-reach gate: a role that passes the gate but does NOT hold `<action>` is outside the
                      subject's reach (404); one that holds it is admitted, whoever it is (a machine-use event: base action
                      manage_machines OR manage_bookings, reach manage_machines).

Default order (no `owner_first`): the action gate answers 403 first, then a stranger that passes it is 404 (a judge route:
`event_authority.get_event` refuses a non-manager 403, then `require_assignment` hides someone else's assignment). A row with
no real action has no gate: every staff role is a stranger except the owner (a review-panel seat).

Runtime proof is the same shape as `all` / `any`: the control (the owner) must have PASSED the gate (a recorded `can()`),
and, for `refuse_handout`, the handler must have ASKED the handout question. Strangers are proved over HTTP by the matrix:
the verdict below decides what each catalogue role must get, and the product has to agree.
"""
OWNED = "owned"
R14D_KINDS = frozenset({OWNED})
ANY_OF, REFUSE_HANDOUT, OWNER_FIRST, EMPTY_OTHERS = "any_of", "refuse_handout", "owner_first", "empty_others"
# 1290 sweep: distinguish a standing staff non-panel caller from a hidden subject; backend/apps/events/hackathons/admission_stage_review.py:35-45
STAFF_REFUSAL = "staff_refusal"
MARKERS = frozenset({ANY_OF, REFUSE_HANDOUT, OWNER_FIRST, EMPTY_OTHERS, STAFF_REFUSAL})
OWNER_SLUG = "space_manager"  # the census control actor owns every subject a builder makes


def split(actions):
    names = set(actions)
    reach = {name for name in names if name.startswith("reach=")}
    return frozenset(names - MARKERS - reach), frozenset(names & MARKERS) | frozenset(reach)


def satisfied(clause, observed):
    from tests.census.adapters.d07_kinds_r13 import ACTION_LOGS, HANDOUT_LOG
    real, markers = split(clause[1])
    if REFUSE_HANDOUT in markers and (HANDOUT_LOG, frozenset()) not in observed:
        return False
    if not real:
        return True
    passed = [any(kind in ACTION_LOGS and action in members for kind, members in observed) for action in real]
    return any(passed) if ANY_OF in markers else all(passed)


def verdict(clauses, slug, held):
    """`refused`, `hidden`, `filtered`, `admitted`, or None when the row has no owned clause."""
    from tests.census.adapters.d07_kinds_r13 import handout_only
    mine = [actions for kind, actions in clauses if kind == OWNED]
    if not mine:
        return None
    if not held:
        return "refused"
    for actions in mine:
        real, markers = split(actions)
        reach = {marker[6:] for marker in markers if marker.startswith("reach=")}
        stranger = not reach & held if reach else slug != OWNER_SLUG
        if OWNER_FIRST in markers and stranger:
            return "hidden"
        if REFUSE_HANDOUT in markers and handout_only(held):
            return "refused"
        if real and (not real & held if ANY_OF in markers else not real <= held):
            return "refused"
        if stranger:
            if STAFF_REFUSAL in markers:
                return "refused"
            return "filtered" if EMPTY_OTHERS in markers else "hidden"
    return "admitted"
