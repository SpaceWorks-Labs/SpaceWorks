"""All optional modules preserve the core staff identity and both membership tracks."""
import pytest
from django.core.cache import cache

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.module_registry import MODULE_KEYS, core_module_keys
from tests.accounts.account_factories import make_membership, make_staff
from tests.modules.switch_matrix_helpers import live_space
from tests.modules.switch_matrix_object_helpers import client_for
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
from tests.stage4.helpers import bearer_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth,
              pytest.mark.area_member_accounts, pytest.mark.area_tenancy]


def authority(body):
    return {key: body[key] for key in ("id", "username", "kind", "staff_roles", "makerspaces")}


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_every_optional_module_cycle_preserves_core_identity_and_authority(native):
    space = live_space("r3a-core-identity", MODULE_KEYS)
    actor = make_staff(space, username="r3a-core-person", access_status="active")
    make_membership(actor, space)
    client = client_for(actor, space, True) if native else bearer_client(actor)
    url = "/api/v1/auth/me"
    initial = client.get(url)
    assert (initial.status_code, initial.data.get("code")) == (200, None)
    expected = authority(initial.data)
    before = (list(User.objects.order_by("pk").values()),
              list(MakerspaceMembership.all_tracks.order_by("pk").values()),
              list(AuditLog.objects.order_by("pk").values()))
    keys = set(MODULE_KEYS) - set(core_module_keys())
    assert keys
    visited = set()
    for key in sorted(keys):
        original = switch(space, key)
        for state in ("off", "restored"):
            if state == "restored":
                switch(space, key, original=original)
            cache.clear()
            with no_domain_writes():
                response = client.get(url)
            assert (response.status_code, response.data.get("code")) == (200, None), (key, state, response.data)
            assert authority(response.data) == expected, (key, state)
            assert (list(User.objects.order_by("pk").values()),
                    list(MakerspaceMembership.all_tracks.order_by("pk").values()),
                    list(AuditLog.objects.order_by("pk").values())) == before, (key, state)
        visited.add(key)
    assert visited == set(MODULE_KEYS) - set(core_module_keys())
