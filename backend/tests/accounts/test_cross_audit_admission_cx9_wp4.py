"""CX9 R03: exact live-account refusals on real browser and native sessions."""
import pytest
from django.core.cache import cache

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct as Product
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.stage4.helpers import bearer_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_tenancy]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("state", ["restricted", "suspended"])
@pytest.mark.parametrize("method", ["get", "post"])
def test_restricted_staff_token_refuses_exactly_without_domain_changes(native, state, method):
    space = live_space("wp4-admission", MODULE_KEYS)
    person = make_staff(space, username="wp4-manager", access_status="active")
    client = client_for(person, space, True) if native else bearer_client(person, recent=True)
    url = f"/api/v1/admin/makerspace/{space.pk}/inventory"
    assert client.get(url).status_code == 200
    User.objects.filter(pk=person.pk).update(access_status=state)
    person.refresh_from_db()
    before = (list(Product.objects.values()), list(MakerspaceMembership.staff_tracks.values()),
              AuditLog.objects.count())
    cache.clear()
    with no_domain_writes():
        response = getattr(client, method)(url, {"name": "Forbidden stock"}, format="json")
    assert response.status_code == 401
    assert response.data["code"] == "account_" + state
    assert (list(Product.objects.values()), list(MakerspaceMembership.staff_tracks.values()),
            AuditLog.objects.count()) == before


@pytest.mark.parametrize("key", ["member_accounts", "membership", "mobile"])
def test_browser_staff_authority_survives_optional_people_modules_removed_and_restored(key):
    from tests.modules.test_switch_matrix_objects_rest_support import switch
    space = live_space("wp4-staff-core", MODULE_KEYS)
    person = make_staff(space, username="wp4-core-manager", access_status="active")
    client = bearer_client(person)
    url = f"/api/v1/admin/makerspace/{space.pk}/inventory"
    staff_before = list(MakerspaceMembership.staff_tracks.values())
    people_before = list(User.objects.values())
    audits = AuditLog.objects.count()
    assert client.get(url).status_code == 200
    original = switch(space, key)
    with no_domain_writes():
        assert client.get(url).status_code == 200
    switch(space, key, original=original)
    with no_domain_writes():
        assert client.get(url).status_code == 200
    assert list(MakerspaceMembership.staff_tracks.values()) == staff_before
    assert list(User.objects.values()) == people_before
    assert AuditLog.objects.count() == audits
