"""unit-scope-wider-5 F6 (decision 2297): a limited manager is offered no billing contact names."""
import pytest
from django.urls import reverse

from apps.managed_hosting.models import HostingInvoice
from tests.admin_api.test_member_scope_b15 import World
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def test_a_limited_manager_reads_no_billing_contact_names(monkeypatch):
    world = World("w5-f6")
    monkeypatch.setattr("apps.managed_hosting.views_space.require_plans_enabled", lambda: None)
    HostingInvoice.objects.create(number="W5-1", makerspace=world.space, makerspace_id_snapshot=world.space.pk,
                                  makerspace_name=world.space.name, amount_minor=100, currency="INR",
                                  due_on="2027-01-01", created_by=world.boss)
    url = reverse("admin-makerspace-hosting-invoices", kwargs={"makerspace_id": world.space.pk})

    def names(actor):
        response = authenticated_client(actor).get(url)
        assert response.status_code == 200, response.data
        return response.data["results"][0]["billing_contact_options"]

    assert names(world.lead) == []
    assert names(world.boss)
