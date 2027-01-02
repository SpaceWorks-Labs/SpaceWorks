"""Per-unit offline payment instructions for the member's own pay view (parity O-B3, H4).

A member who belongs to a unit (district, chapter, branch) pays that unit's treasurer, so the instructions
shown for a charge are the NEAREST ancestor's (the unit's own first), falling back to the space-wide
`MakerspaceBillingSettings.payment_instructions` when no unit on the path has any. The answer names the unit it
came from so the page can say "from the Kochi chapter".

Rules that keep this safe:
* only the charge's OWN member gets it (`viewer.pk == payment.member_id`); pay links, donations and staff views
  never call it with a viewer, so they keep the space-wide text and learn nothing about units;
* only while `membership.units` is on for the charge's space (switch off = the unit data is ignored);
* resolved per page in two unit queries after checking which spaces have units enabled;
* a unit with its own instructions replaces the space's UPI QR too (the QR points at the space's VPA, which
  would send a chapter's money to the wrong account) -- the caller hides `upi` when this returns a hit.
"""

from django.db.models import F, Q


def resolve_unit_instructions(rows, viewer):
    """`{payment_id: {"text": str, "unit": {"id","name","code"}}}` for the viewer's own charges that have one."""
    from apps.makerspaces.capability_eligibility import feature_enabled_servable_ids
    from apps.makerspaces.models_member_units import MemberUnit, MembershipUnit

    if viewer is None or not getattr(viewer, "is_authenticated", False):
        return {}
    own = [row for row in rows if row.member_id is not None and row.member_id == viewer.pk]
    if not own:
        return {}
    spaces = set(feature_enabled_servable_ids({row.makerspace_id for row in own}, "membership.units"))
    own = [row for row in own if row.makerspace_id in spaces]
    if not own:
        return {}
    assigned = MembershipUnit.objects.filter(
        makerspace_id__in=spaces, membership__user_id=viewer.pk, membership__makerspace_id=F("makerspace_id"),
        unit__makerspace_id=F("makerspace_id"),
    ).values_list("makerspace_id", "unit__path")
    paths = {}
    scope = Q(pk__in=[])
    for space_id, path in assigned:
        if not path.startswith("/") or not path.endswith("/"):
            continue
        ancestors = []
        while path != "/":
            ancestors.append(path)
            path = path.rsplit("/", 2)[0] + "/"
        paths[space_id] = ancestors
        scope |= Q(makerspace_id=space_id, path__in=ancestors)
    candidates = {(node.makerspace_id, node.path): node for node in MemberUnit.objects.filter(scope).exclude(
        payment_instructions__regex=r"^\s*$").only("id", "makerspace_id", "path", "name", "code", "payment_instructions")}
    result = {}
    for row in own:
        nearest = next((candidates[row.makerspace_id, path] for path in paths.get(row.makerspace_id, ())
                        if (row.makerspace_id, path) in candidates), None)
        if nearest is None:
            continue
        result[row.pk] = {"text": nearest.payment_instructions,
                          "unit": {"id": nearest.pk, "name": nearest.name, "code": nearest.code}}
    return result
