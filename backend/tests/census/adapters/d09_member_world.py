"""Member / outsider / anonymous principals for non-staff D09 mounts, built through the real services.

The base (staff) seeded world supplies the tenant; this adds an ACTIVE member of that space, a member of a
DIFFERENT space (the outsider) and an anonymous client. Both JWT transports are real (clients_for).
"""
from types import SimpleNamespace
from uuid import uuid4

from rest_framework.test import APIClient


def member_world(base):
    from apps.accounts.models import User
    from tests.accounts.account_factories import make_membership
    from tests.census.inventory_census_D07 import clients_for
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

    suffix = uuid4().hex[:10]
    other = live_space("census-other-" + suffix, MODULE_KEYS)

    def person(space, tag):
        user = User.objects.create_user(username=f"d09-{tag}-{suffix}", email=f"d09-{tag}-{suffix}@example.test",
                                        password="password")
        make_membership(user, space)
        return user

    member, outsider = person(base.space, "member"), person(other, "outsider")
    return SimpleNamespace(
        space=base.space, actor=member, staff=base.actor, objects=dict(base.objects),
        clients=clients_for(member, base.space), other_space=other, outsider=outsider,
        outsider_clients=clients_for(outsider, other), anon=APIClient())
