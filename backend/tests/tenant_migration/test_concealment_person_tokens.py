"""Delegated bearers learn about a read-only space only with standing there."""

import pytest

from apps.accounts.credential_revocation import revoke_all_credentials
from apps.accounts.models import User
from apps.space_controls.services_access import set_read_only
from tests.accounts.account_factories import make_membership
from tests.api_r2.test_person_credentials import _bearer
from tests.census.switches_census_D13 import world
from tests.census.test_connections_census_D13_write_routes import route
from tests.hardware_requests.test_phase2_person_credential_boundary import delegated_credential
from tests.makerspaces.test_hidden_space_and_export_1129 import MISSING
from tests.return_helpers import make_member, make_space


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("kind", ["pat", "oauth"])
def test_delegated_bearer_concealment_for_read_only_space(kind, settings):
    settings.API_CLIENT_AUTH_REQUIRED = False
    settings.HMAC_PROTECTED_PATH_PREFIXES = ["/api/v1/public/"]
    space = world("person-token-read-only", {"bulk_import"})
    member = make_member("read-only-token-member", space)
    make_membership(member, space)
    home = make_space("person-token-outsider-home")
    outsider = make_member("read-only-token-outsider", home)
    member_client = _bearer(delegated_credential(kind, member, space))
    outsider_client = _bearer(delegated_credential(kind, outsider, home))

    root = User.objects.get(username="d13-settings-root")
    set_read_only(root, space.pk, "Verify delegated bearer concealment for a read-only space.")
    path, body, _ = route(space, "bulk_import")

    refused = member_client.post(path, body, format="json")
    assert (refused.status_code, refused.json()["code"]) == (423, "space_read_only"), refused.content

    concealed = outsider_client.post(path, body, format="json")
    assert (concealed.status_code, concealed.json()["code"]) == (404, "not_found"), concealed.content

    revoke_all_credentials(member, reason="Verify revoked bearer concealment.")
    missing_path = path.replace(f"/makerspace/{space.pk}/", f"/makerspace/{MISSING}/")
    missing = member_client.post(missing_path, body, format="json")
    revoked = member_client.post(path, body, format="json")
    assert (missing.status_code, missing.json()["code"]) == (401, "authentication_failed"), missing.content
    assert (revoked.status_code, revoked.json()["code"]) == (401, "authentication_failed"), revoked.content
