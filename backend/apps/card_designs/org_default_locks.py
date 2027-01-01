"""Space rows for a move of an organisation's default card (`org_default_home`), locked before the first one changes.

The move counts pictures in the space it leaves and in the new home. A caller that locks only the space it changes,
and lets the move lock the other one later, takes two space rows in any order: two of them then wait for each other.
So every caller calls this first. It takes the rows by PK, each at once as strong as it is needed.

What is read here is read without a lock. When it changes before the rows are held, `rehome` still decides on the
state under the organisation's lock and locks what it needs itself.
"""
from apps.core.lock_order import enter_pii_fence, lock_makerspace_rows
from apps.tenant_rls.context import bind

from .models import CardDesign
from .org_default import in_use_space_ids, is_in_use, owned_space_ids, owner_organization_id


def _holder(organization_id):
    return CardDesign.objects.filter(
        organization_id=organization_id, domain="member_cards", event__isnull=True,
    ).values_list("makerspace_id", flat=True).first()


def _lock(changed, others):
    """`changed` as its caller locks them (FOR UPDATE, behind their privacy fence), the others as the move does."""
    others = set(others) - {None, *changed}
    if not others:
        return  # no other space: the caller's own lock is the first and only one
    enter_pii_fence(changed)
    for pk in sorted({*changed, *others}):
        list(lock_makerspace_rows((pk,), role="lock_only", no_key=pk in others, pii_tenants=()))


def lock_for_use_change(makerspace_id, *, in_use):
    """Before a space is archived, paused or moved away (`in_use=False`), or comes back (`in_use=True`)."""
    with bind(None):
        organization_id = owner_organization_id(makerspace_id)
        holder = _holder(organization_id) if organization_id else None
        if holder is None:
            return
        used = set(in_use_space_ids(organization_id)) - {makerspace_id}
        if in_use:
            used.add(makerspace_id)
        if holder not in used:  # a holder still in use keeps the card: nothing moves
            _lock((makerspace_id,), (holder, min(used, default=None)))


def lock_for_link_change(organization_id, makerspace_id, *, owned):
    """Before a space's link to an organisation is made, changed or removed. `owned`: the organisation owns it after."""
    from apps.makerspaces.models import Makerspace
    with bind(None):
        holder = _holder(organization_id)
        if holder is None:
            return
        used = set(in_use_space_ids(organization_id)) - {makerspace_id}
        space = Makerspace.objects.filter(pk=makerspace_id).first() if owned else None
        if space is not None and is_in_use(space):
            used.add(makerspace_id)
        _lock((makerspace_id,), (holder, min(used, default=None)))


def lock_for_unlinks(links):
    """Before several links go in one transaction: each step moves the card to a space of the list or to the first
    one that stays."""
    removed = {}
    for row in links:
        removed.setdefault(row.organization_id, set()).add(row.makerspace_id)
    others = set()
    with bind(None):
        for organization_id, gone in removed.items():
            holder = _holder(organization_id)
            if holder is not None:
                others |= {holder, min(set(in_use_space_ids(organization_id)) - gone, default=None)}
        _lock(tuple(sorted(set().union(*removed.values()))), others)


def lock_for_create(organization_id):
    """Before the default card is asked for again: its row may have to move to the first space in use."""
    with bind(None):
        used = in_use_space_ids(organization_id)
        if used:
            _lock((used[0],), (_holder(organization_id),))


def homes_after_purge(makerspace_id):
    """The spaces that get a default card when this one is purged; `tenant_purge_scope` locks them with its own."""
    from apps.tenant_migration.cutover import has_active_migrated_out_handoff
    homes = set()
    with bind(None):
        for organization_id in CardDesign.objects.filter(
                makerspace_id=makerspace_id, organization__isnull=False, domain="member_cards", event__isnull=True,
        ).values_list("organization_id", flat=True):
            used = [pk for pk in in_use_space_ids(organization_id) if pk != makerspace_id]
            others = (pk for pk in owned_space_ids(organization_id)
                      if pk != makerspace_id and not has_active_migrated_out_handoff(pk))
            homes.add(used[0] if used else next(others, None))
    return homes - {None}
