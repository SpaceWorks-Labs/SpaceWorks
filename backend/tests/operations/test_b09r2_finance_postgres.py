"""backend-B09-r2 F3 (PostgreSQL): the finance screens show a unit-limited reader none of the other unit's money."""
import pytest
from django.urls import reverse

from tests.operations.test_b10_unit_scope_postgres import _world
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def test_space_records_are_refused_and_the_summary_stays_in_the_unit():
    world = _world("b09r2-finance")
    entries = reverse("finance-entries", kwargs={"makerspace_id": world.space.pk})
    refused = authenticated_client(world.lead).get(entries)
    assert refused.status_code == 403 and refused.json()["code"] == "unit_scope_forbids"
    assert authenticated_client(world.boss).get(entries).status_code == 200
    summary = authenticated_client(world.lead).get(
        reverse("finance-summary", kwargs={"makerspace_id": world.space.pk}))
    assert summary.status_code == 200
    assert all(float(row["expenses"]) == 0 for row in summary.json()["rows"])
