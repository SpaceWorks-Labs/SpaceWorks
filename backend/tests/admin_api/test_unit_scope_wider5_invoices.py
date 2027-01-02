"""unit-scope-wider-5 F6 (decision 2297): a limited manager is offered no billing contact names, and reads no ids.

The case marked `django_db` needs PostgreSQL; the other does not.
"""
from datetime import date
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse

from apps.managed_hosting import views_space
from apps.managed_hosting.models import HostingInvoice
from tests.admin_api.test_member_scope_b15 import World
from tests.return_helpers import authenticated_client


@pytest.mark.parametrize("whole_space, ids", [(True, [4, 9]), (False, [])])
def test_only_whole_space_staff_read_the_ids_of_the_billing_contacts(monkeypatch, whole_space, ids):
    """sensitive-routes L2: the real handler and serializer, with the rows and the unit question stubbed."""
    row = HostingInvoice(pk=1, number="W5-2", makerspace_name="Space", amount_minor=100, currency="INR",
                         due_on=date(2027, 1, 1), status="paid", billing_contact_ids=[4, 9])
    row._prefetched_objects_cache = {"receipts": []}
    rows = NS(prefetch_related=lambda *a: rows, exclude=lambda **k: rows)
    monkeypatch.setattr(views_space, "_space", lambda *a, **_more: NS(pk=7))
    monkeypatch.setattr(views_space, "HostingInvoice", NS(objects=NS(filter=lambda **k: rows)))
    monkeypatch.setattr(views_space, "reads_money", lambda *a: whole_space)
    view = views_space.SpaceInvoiceListView()
    monkeypatch.setattr(view, "paginate_queryset", lambda found: [row])
    monkeypatch.setattr(view, "get_paginated_response", lambda data: data)
    assert [item["billing_contact_ids"] for item in view.get(NS(user=None), 7)] == [ids]


@pytest.mark.django_db(transaction=True)
def test_a_limited_manager_reads_no_billing_contact_names(monkeypatch):
    world = World("w5-f6")
    monkeypatch.setattr("apps.managed_hosting.views_space.require_plans_enabled", lambda: None)
    HostingInvoice.objects.create(number="W5-1", makerspace=world.space, makerspace_id_snapshot=world.space.pk,
                                  makerspace_name=world.space.name, amount_minor=100, currency="INR",
                                  due_on="2027-01-01", created_by=world.boss, billing_contact_ids=[world.boss.pk])
    url = reverse("admin-makerspace-hosting-invoices", kwargs={"makerspace_id": world.space.pk})

    def names(actor):
        response = authenticated_client(actor).get(url)
        assert response.status_code == 200, response.data
        return response.data["results"][0]

    limited, whole = names(world.lead), names(world.boss)
    assert (limited["billing_contact_options"], limited["billing_contact_ids"]) == ([], [])
    assert whole["billing_contact_options"] and whole["billing_contact_ids"] == [world.boss.pk]
