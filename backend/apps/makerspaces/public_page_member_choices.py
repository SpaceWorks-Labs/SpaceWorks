"""The people a page editor may name in a team section, so nobody has to know a profile number (screens-07 F19)."""

from rest_framework import serializers as s

from .models_profiles import MemberProfile
from .public_profile_access import account_is_open_web

LIMIT = 500


class MemberChoice(s.Serializer):
    profile_id = s.IntegerField(help_text="The value a team entry of kind `member` stores.")
    name = s.CharField()
    handle = s.CharField()


def member_choices(spaces, actor=None, action=None):
    return choices_state(spaces, actor, action)["member_choices"]


def choices_state(spaces, actor=None, action=None):
    """The people, and whether more than LIMIT qualify so the picker can say that it is not everyone.

    Active members of `spaces` whose profile anyone on the web can already open, by name.

    The same rule as `profile_is_public`, which saving and publishing check again.
    """
    from .account_profile import public_display_name_for_user
    from .account_profile_minors import open_web_profiles
    from .platform import module_enabled
    from .servability import is_servable

    from django.db.models import Q

    from .member_unit_scope import narrow_user_queryset

    ids = [space.pk for space in spaces if is_servable(space) and module_enabled(space, "membership")]
    people = MemberProfile.objects.filter(membership__makerspace_id__in=ids)
    if actor is not None:  # decision 2196: a unit-limited editor picks from their own unit
        within = Q(pk__in=[])
        for space_id in ids:
            within |= Q(pk__in=narrow_user_queryset(people.filter(membership__makerspace_id=space_id), actor,
                                                    space_id, "membership__user_id", action).values("pk"))
        people = people.filter(within)
    rows = list(people.filter(
        membership__status="active",
        membership__user__public_handle__isnull=False,
        membership__user__account_profile__is_visible=True,
        membership__user__account_profile__public_visible=True,
        membership__user__account_profile__public_consented_at__isnull=False,
    ).select_related("membership__user__public_handle").order_by("membership__user__display_name", "pk")[:LIMIT + 1]) if ids else []
    cut, rows = len(rows) > LIMIT, rows[:LIMIT]
    accounts = {row.user_id: row for row in open_web_profiles().filter(
        user_id__in={row.membership.user_id for row in rows})} if rows else {}
    result = []
    for row in rows:
        user = row.membership.user
        if account_is_open_web(user, has_handle=True, account=accounts.get(user.pk)):
            handle = user.public_handle.handle
            result.append({"profile_id": row.pk, "name": public_display_name_for_user(user, handle), "handle": handle})
    return {"member_choices": result, "member_choices_cut": cut}


def owner_choices_state(kind, owner, actor=None):
    from apps.accounts import rbac
    if kind == "makerspace":
        return choices_state([owner], actor, rbac.Action.MANAGE_MAKERSPACE)
    from .models import Makerspace
    return choices_state(Makerspace.objects.filter(organization_links__organization=owner).distinct(), actor,
                         rbac.Action.MANAGE_MAKERSPACE)
