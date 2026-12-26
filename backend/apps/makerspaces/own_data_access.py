"""A person's own data does not depend on the state of their membership (decision 2362).

A restricted, suspended or former member may ask for a copy of their data, open one staff prepared and withdraw an
erasure request (decision 2364). This admits nothing else: every other member route keeps its own rule
(`own_active_membership`, `active_membership`), and these routes are the only ones a restricted or suspended session
reaches (`accounts.restricted_admission`).
"""
from apps.accounts.models import User
from apps.accounts.restricted_admission import state_may_sign_in
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.servability import servable_queryset


def _live_person(user) -> bool:
    return bool(
        isinstance(user, User) and user.pk and user.is_active and user.account_kind == "member"
        and user.retired_at is None and user.merged_into_id is None
        and not user.is_walk_in and not user.is_tenant_dump_stub and state_may_sign_in(user)
    )


def own_data_membership(user, makerspace_id):
    """The person's own membership here, active or ended, or None: then this space holds nothing for them to ask for."""
    if not _live_person(user):
        return None
    rows = MakerspaceMembership.objects.select_related("makerspace").filter(user=user, makerspace_id=makerspace_id)
    return servable_queryset(rows, relation="makerspace").first()
