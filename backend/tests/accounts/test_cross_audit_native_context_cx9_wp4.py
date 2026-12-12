"""A staff device stays fixed to one tenant even when its person staffs two."""
import pytest

from apps.accounts.models import DeviceGrant
from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct as Product
from tests.accounts.account_factories import grant_staff_role, make_staff
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_mobile, pytest.mark.area_auth,
              pytest.mark.area_tenancy]


@pytest.mark.parametrize("selection", ["missing", "home_header_away_path", "away_header_away_path"])
@pytest.mark.parametrize("method", ["get", "post"])
def test_second_local_staff_track_cannot_retarget_fixed_native_grant(selection, method):
    home = live_space("wp4-native-home", MODULE_KEYS)
    away = live_space("wp4-native-away", MODULE_KEYS)
    person = make_staff(home, username="wp4-native-manager", access_status="active")
    grant_staff_role(person, away)
    client = client_for(person, home, True)
    home_url = f"/api/v1/admin/makerspace/{home.pk}/inventory"
    assert client.get(home_url).status_code == 200
    grant = DeviceGrant.objects.get(user=person)
    before = list(DeviceGrant.objects.values())
    stock, audits = list(Product.objects.values()), AuditLog.objects.count()
    if selection == "missing":
        client._credentials.pop("HTTP_X_MAKERSPACE_ID")
        url = home_url
    else:
        url = f"/api/v1/admin/makerspace/{away.pk}/inventory"
        if selection == "away_header_away_path":
            client._credentials["HTTP_X_MAKERSPACE_ID"] = str(away.pk)
    with no_domain_writes():
        response = getattr(client, method)(url, {"name": "Forbidden retarget"}, format="json")
    assert response.status_code == 403
    assert response.data["code"] == "permission_denied"
    assert list(DeviceGrant.objects.values()) == before
    assert list(Product.objects.values()) == stock
    assert AuditLog.objects.count() == audits
    grant.refresh_from_db()
    assert (grant.user_id, grant.authority, grant.staff_makerspace_id, grant.status) == (
        person.pk, "staff", home.pk, "active")
    client._credentials["HTTP_X_MAKERSPACE_ID"] = str(home.pk)
    assert client.get(home_url).status_code == 200
