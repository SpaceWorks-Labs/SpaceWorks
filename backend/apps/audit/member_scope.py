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


def reads_whole_space(actor, makerspace_id):
    """Does the actor read every row of the space: every area, and no member limit?"""
    from . import areas
    held = areas.areas_for_actions(rbac.effective_actions(actor, makerspace_id))
    return areas.PLATFORM in held and member_scope_q(actor, makerspace_id) is None


def scope_audit_members(actor, queryset, *, makerspace_id=None):
    """Narrow one space's rows, or every space the reader is confined in."""
    if makerspace_id is None:
        from .area_scope import audit_reader_spaces
        spaces = audit_reader_spaces(actor)
        spaces = () if spaces is rbac.ALL else sorted(spaces)
    else:
        spaces = (makerspace_id,)
    for space_id in spaces:
        visible = member_scope_q(actor, space_id)
        if visible is not None:
            queryset = queryset.filter(~Q(makerspace_id=space_id) | visible)
    return queryset
