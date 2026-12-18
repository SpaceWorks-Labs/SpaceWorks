"""MACH-FINISH (rule 1215): the asset warranty upsert refuses another space's asset exactly like a missing one."""
import pytest
from django.urls import reverse

from tests.return_helpers import authenticated_client, make_member, make_space
from tests.test_warranty import make_asset, warranty_payload

pytestmark = pytest.mark.django_db


def test_a_foreign_asset_is_the_missing_asset_and_the_home_asset_takes_the_warranty():
    home, other = make_space("mfin-war-h"), make_space("mfin-war-f")
    manager = make_member("mfin-war-manager", home)
    own, theirs = make_asset(home, tag="H-1", serial="H1"), make_asset(other, tag="F-1", serial="F1")
    client = authenticated_client(manager)
    put = lambda pk: client.put(reverse("admin-asset-warranty", kwargs={"pk": pk}), warranty_payload(), format="json")  # noqa: E731
    foreign, missing = put(theirs.pk), put(2_147_000_000)
    assert (foreign.status_code, foreign.content) == (missing.status_code, missing.content), (foreign.content, missing.content)
    assert (foreign.status_code, foreign.data["code"]) == (404, "not_found"), foreign.data
    control = put(own.pk)
    assert control.status_code == 200, control.data
    assert control.data["asset_id"] == own.pk
