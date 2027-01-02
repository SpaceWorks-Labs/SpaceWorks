"""What a reader confined to member units or groupings may see of the audit log (decisions 960, 2204).

Shared by the activity feed and the audit list, so one screen can never show what the other hides.
A confined reader keeps the entries about members in their scope, plus their own actions that name no
member. Everything else is hidden: an entry with no resolvable member may still show another unit's
person as its actor, so it fails closed.
"""

from django.db.models import Q

from apps.accounts import rbac

MEMBERSHIP_TARGET = "makerspaces.makerspacemembership"


def about_members(ids):
    ids = list(ids)
    return (Q(target_type=MEMBERSHIP_TARGET, target_id__in=[str(i) for i in ids])
            | Q(meta__membership_id__in=ids))


def member_scope_q(actor, makerspace_id):
    """None for a reader who is not confined in this space."""
    from apps.makerspaces.member_unit_scope import allowed_member_ids
    allowed = allowed_member_ids(actor, makerspace_id, rbac.Action.MANAGE_MEMBERS)
    if allowed is None:
        return None
    # The viewer's own actions stay visible only when they name no member: one about a member who has since
    # left their scope must not keep exposing that member.
    names_member = Q(target_type=MEMBERSHIP_TARGET) | Q(meta__membership_id__isnull=False)
    return about_members(allowed) | (Q(actor_id=actor.pk) & ~names_member)


def known_actors(context, makerspace_id):
    """The people an audit entry may name to the reader of a page (decision 2375). The entry itself always stays."""
    from apps.makerspaces.colleague_names import on_page
    return on_page(context, makerspace_id, (rbac.Action.MANAGE_MEMBERS,))


def known_actor_q(reader, makerspace_id=None):
    """The rows whose actor the reader may know, for a filter or a search by who did it: it must tell no hidden name."""
    query = Q()
    for space_id in _confinable_spaces(reader, makerspace_id):
        known = known_actors({"actor": reader}, space_id)
        if known.limited:  # for an unlimited reader `q` is empty, and `x | Q()` is `x`: it would drop the whole space
            query &= ~Q(makerspace_id=space_id) | known.q("actor_id")
    return query


def _confinable_spaces(actor, makerspace_id):
    if makerspace_id is not None:
        return (makerspace_id,)
    from .area_scope import audit_reader_spaces
    spaces = audit_reader_spaces(actor)
    return () if spaces is rbac.ALL else sorted(spaces)


def reads_whole_space(actor, makerspace_id):
    """Does the actor read every row of the space: every area, and no member limit?"""
    from . import areas
    held = areas.areas_for_actions(rbac.effective_actions(actor, makerspace_id))
    return areas.PLATFORM in held and member_scope_q(actor, makerspace_id) is None


def scope_audit_members(actor, queryset, *, makerspace_id=None):
    """Narrow one space's rows, or every space the reader is confined in."""
    for space_id in _confinable_spaces(actor, makerspace_id):
        visible = member_scope_q(actor, space_id)
        if visible is not None:
            queryset = queryset.filter(~Q(makerspace_id=space_id) | visible)
    return queryset
