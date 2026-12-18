"""Bulk-import routes with real person and connected-app bearer credentials."""
import pytest
from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct
from tests.api_r2.test_person_credentials import _bearer
from tests.hardware_requests.test_phase2_person_credential_boundary import delegated_credential
from tests.return_helpers import make_member
from tests.census.creator_observations_census_D01 import snapshot
from tests.census.switches_census_D13 import flip_module, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_bulk_import, pytest.mark.area_api_contract]


@pytest.mark.parametrize("credential", ["pat", "oauth"], ids=["person-token", "app-bearer"])
def test_import_route_token_on_off_and_restore_keeps_the_same_product(credential, settings):
    settings.API_CLIENT_AUTH_REQUIRED = False
    settings.HMAC_PROTECTED_PATH_PREFIXES = ["/api/v1/public/"]
    space = world("d13-import-credential", {"bulk_import"})
    actor = make_member("d13-import-token-manager", space)
    raw = delegated_credential(credential, actor, space)
    assert raw.startswith("swpat_" if credential == "pat" else "swoa_")
    client = _bearer(raw)
    path = f"/api/v1/admin/makerspace/{space.pk}/inventory/import/apply"
    body = {"rows": [{"name": "D13 retained caliper", "total_quantity": "1", "available_quantity": "1"}]}
    logs = AuditLog.objects.filter(makerspace=space, action="inventory.bulk_imported")
    before_logs = logs.count()
    response = client.post(path, body, format="json")
    assert response.status_code == 200, response.content
    assert (response.data["applied"], response.data["created"], response.data["updated"], response.data["partial"]) == (True, 1, 0, False)
    assert logs.count() == before_logs + 1
    product = InventoryProduct.objects.get(makerspace=space, name="D13 retained caliper")
    kept = snapshot((InventoryProduct.objects.filter(pk=product.pk),))

    flip_module(space, "bulk_import", on=False)
    audits = snapshot((AuditLog.objects.all(),))
    response = client.post(path, body, format="json")
    assert (response.status_code, str(response.data["code"]), str(response.data["module"])) == (404, "module_disabled", "bulk_import")
    assert snapshot((InventoryProduct.objects.filter(pk=product.pk),)) == kept
    assert snapshot((AuditLog.objects.all(),)) == audits

    flip_module(space, "bulk_import", on=True)
    response = client.post(path, body, format="json")
    assert response.status_code == 200, response.content
    assert (response.data["applied"], response.data["created"], response.data["updated"], response.data["partial"]) == (True, 0, 1, False)
    product.refresh_from_db()
    assert (product.total_quantity, product.available_quantity) == (1, 1)
    assert InventoryProduct.objects.filter(makerspace=space).values_list("pk", flat=True).get() == product.pk
    assert logs.count() == before_logs + 2
