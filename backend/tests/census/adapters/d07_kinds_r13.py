"""Round 13 verdict kind for the D07 role census (decision 1064): `any_except`, an any-of gate with named exclusions.

`("any_except", (<action>..., <exclusion>...))` reads "admitted when the actor holds ANY of the listed actions, unless an
exclusion applies". The exclusions are written as pseudo-actions (they are never real grants):

* `refuse_handout_only`  - a counter-only role (`rbac.is_handout_only`) is refused 403 (decision 224(d): the desk role
  holds view_inventory for item lookup, but reports, exports and the notification inbox are a manager's surface);
* `hide_handout_only`    - the same role is answered 404 (AreaOverview: "the counter roles get a counter-only API");
* `refuse_machine_only`  - a machine-scoped role (`role_scope.is_machine_only`) is refused 403 (the notification inbox
  carries no machine provenance, so it is withheld from per-type maintainers even though MANAGE_MACHINES implies
  MANAGE_PRINTING, one of the listed actions).

Why a kind and not an `any` row: the Handover role holds view_inventory, so `any(view_inventory, ...)` would call it
admitted while the handler refuses it. The oracles below decide the exclusions from the role's held actions, never
from what the handler did; `test_kinds_r13_census_D07.py` proves each oracle equals the product predicate for every
catalogue role, so a new role or a changed HANDOUT_ACTIONS turns it red.

Runtime proof (the same shape as the other kinds): the Space Manager control must have PASSED one of the listed
actions (a recorded can(), an action-scope lookup, or a set-membership test) and must have ASKED each named exclusion
(`recorded_authority` logs the question, `HANDOUT_LOG` / `MACHINE_LOG`, without the opaque whole-set read that
`is_handout_only` performs). Mixed with other kinds, the other kinds decide a refusal first (see `d07_authority.verdict`).
"""
ANY_EXCEPT = "any_except"
R13_KINDS = frozenset({ANY_EXCEPT})
REFUSE_HANDOUT, HIDE_HANDOUT, REFUSE_MACHINE = "refuse_handout_only", "hide_handout_only", "refuse_machine_only"
EXCLUSIONS = frozenset({REFUSE_HANDOUT, HIDE_HANDOUT, REFUSE_MACHINE})
HANDOUT_LOG, MACHINE_LOG = "handout_question", "machine_only_question"
ACTION_LOGS = frozenset({"all", "any", "filter"})
# The one catalogue role whose census actor is a SCOPED type manager (`staff_account(..., machine_types=kinds)` in the
# matrix world): `is_machine_only` also needs a non-exempt machine scope, which a held-action set cannot show.
MACHINE_SCOPED_SLUGS = frozenset({"machine_manager"})


def split(actions):
    """(real actions, exclusions) of one clause."""
    names = set(actions)
    return frozenset(names - EXCLUSIONS), frozenset(names & EXCLUSIONS)


def handout_only(held):
    """`rbac.is_handout_only` from a held action set: only handout actions, at least one beyond view_inventory."""
    from apps.accounts.rbac_actions import Action
    handout = {Action.VIEW_INVENTORY, Action.ASSIGN_BOX, Action.ISSUE_REQUEST, Action.ISSUE_DIRECT_LOAN,
               Action.RETURN_REQUEST, Action.UPLOAD_EVIDENCE, Action.COLLECT_SERVICE_REQUEST, Action.RECORD_PAYMENT}
    return bool(held) and set(held) <= handout and bool(set(held) & (handout - {Action.VIEW_INVENTORY}))


def machine_only(slug, held):
    """`role_scope.is_machine_only` for the census actors: a scoped manage_machines holder with nothing wider."""
    return (slug in MACHINE_SCOPED_SLUGS and "manage_machines" in held
            and not ({"view_inventory", "manage_makerspace"} & set(held)))


def satisfied(clause, observed):
    """The control passed one listed action and the handler asked every named exclusion."""
    _kind, actions = clause
    real, exclusions = split(actions)
    passed = any(kind in ACTION_LOGS and members & real for kind, members in observed)
    asked = ((REFUSE_HANDOUT not in exclusions and HIDE_HANDOUT not in exclusions) or (HANDOUT_LOG, frozenset()) in observed) \
        and (REFUSE_MACHINE not in exclusions or (MACHINE_LOG, frozenset()) in observed)
    return passed and asked


def verdict(clauses, slug, held):
    """The verdict for the `any_except` clauses of one row, or None when the row has none."""
    mine = [actions for kind, actions in clauses if kind == ANY_EXCEPT]
    if not mine:
        return None
    if held and any(HIDE_HANDOUT in split(actions)[1] and handout_only(held) for actions in mine):
        return "hidden"  # decided before any action gate: the handler answers the counter role first
    for actions in mine:
        real, exclusions = split(actions)
        if not set(real) & set(held):
            return "refused"
        if REFUSE_HANDOUT in exclusions and handout_only(held):
            return "refused"
        if REFUSE_MACHINE in exclusions and machine_only(slug, held):
            return "refused"
    return "admitted"
