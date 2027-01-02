"""Round 14 lane E verdict kind for the D07 role census: `requester_only` (card jobs).

`("requester_only", ())` reads "the object belongs to the person who made it, and nobody else may tell it exists".
A card job is read, cancelled and downloaded only by its requester (`jobs.visible_to` -> `jobs.get_any` raises 404 for any
other account; the platform superadmin is outside the catalogue roles). No tenant action gates the route, so no recorded
`can()` can prove the clause; the proof is the HTTP matrix itself, run over a REAL job requested by the Space Manager
control actor:

* the control actor (the requester) is admitted;
* every other catalogue role that holds a staff action meets the handler's own object lookup and gets the uniform
  404 (an object-level concealment, decision 733, never a 403 that would confirm the job exists);
* a role with no staff action at all (the member) is refused 403 at the route (the staff-class surface gate), before any lookup.
"""
REQUESTER_ONLY = "requester_only"
R14E_KINDS = frozenset({REQUESTER_ONLY})
REQUESTER_SLUG = "space_manager"  # the census control actor, who requests every subject job


def satisfied(clause, observed):
    """No tenant action is recorded for an ownership gate; the matrix proves it by real requests for every role."""
    return True


def verdict(clauses, slug, held):
    """`admitted` / `hidden` / `refused` for a row made only of `requester_only`, or None when the row has none."""
    mine = [kind for kind, _actions in clauses if kind in R14E_KINDS]
    if not mine:
        return None
    if slug == REQUESTER_SLUG:
        return "admitted"
    return "hidden" if held else "refused"
