"""backend-B22 F9: a space's hosting invoices come in pages like every other list (PostgreSQL)."""
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.managed_hosting.models import HostingInvoice
from tests.accounts.account_factories import make_staff
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform]


def test_the_space_invoice_list_is_paginated_and_hides_void_ones(settings):
    settings.MANAGED_PLANS_ENABLED = True
    space = make_space("invoice-pages")
    for number in range(26):
        HostingInvoice.objects.create(
            number=f"B22-{number}", makerspace=space, makerspace_id_snapshot=space.pk, makerspace_name=space.name,
            description="Hosting", amount_minor=100, currency="INR", due_on=timezone.localdate(),
            status="void" if number == 0 else "open", voided_at=timezone.now() if number == 0 else None)
    client = APIClient()
    client.force_authenticate(make_staff(space, username="invoice-pages-manager"))
    url = f"/api/v1/admin/makerspace/{space.pk}/hosting-invoices"
    first, second = client.get(url).json(), client.get(url, {"page": 2}).json()
    assert (first["count"], len(first["results"]), len(second["results"])) == (25, 24, 1)
    assert first["previous"] is None and second["next"] is None
    assert len({row["id"] for page in (first, second) for row in page["results"]}) == 25
