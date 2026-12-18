"""Round 32 lane B shard 12 (decisions 627, 760, 1016): To-Buy purchases and the archive-request cooldown.

* ``procurement.services_bought.mark_bought``  the item is stamped ``received_at`` / ``ordered_at`` with the call instant and the expense is dated the space's LOCAL today (``end - 1us`` of the scenario day
  gives the scenario date, ``end`` the next local day). World: ``tests/procurement/test_mark_bought.py`` (inventory manager, hardware item), space in New York.
* ``makerspaces.limits_usage._print_requests``  the monthly print allowance counts requests created in the UTC calendar month of the clock (operator accounting period): of four requests at
  ``month_start - 1us``, ``month_start``, ``next_month - 1us`` and ``next_month`` exactly the middle two count.
* ``warranty.views_report.MakerspaceWarrantyReportView.get``  warranty status is judged on the space's LOCAL day: a warranty that expires on the scenario date is not expired at ``end - 1us`` and is expired at ``end`` (``status=expired``
  keeps ``warranty_expires_on < local today``).
* ``makerspaces.archive_requests.create``  after a request is withdrawn, a new one is refused while the previous ``requested_at > now - COOLDOWN`` (1 elapsed hour); exactly at the cooldown it is accepted.
"""
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from tests.census.round11_mk_world_census_D04 import fill, freeze_module, mk_world, stamp
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def bought(case, patch):
    from apps.makerspaces import local_time
    from apps.makerspaces.models import MakerspaceMembership
    from apps.payments.models_ledger_entries import LedgerEntry
    from apps.procurement.models import ToBuyItem
    from apps.procurement.services_bought import mark_bought
    from tests.procurement.test_mark_bought import space_with
    from tests.return_helpers import make_member
    space = space_with("r32b-" + uuid4().hex[:8])
    space.timezone = "America/New_York"
    space.save(update_fields=["timezone"])
    manager = make_member("r32b-im-" + uuid4().hex[:8], space, MakerspaceMembership.Role.INVENTORY_MANAGER)
    end = case.bounds[1]
    for at, local in ((end - EDGE, case.date), (end, case.date + DAY)):
        item = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Glue " + at.isoformat(), quantity=2)
        freeze(patch, at)
        freeze_module(patch, local_time, at)
        done = mark_bought(manager, item, amount=Decimal("10.00"), currency="usd", method="cash")
        assert (done.status, done.received_at, done.ordered_at) == ("received", at, at), (case.name, at)
        entry = LedgerEntry.objects.get(source_kind="procurement.to_buy", source_id=str(item.pk))
        assert entry.entry_date == local, (case.name, at, entry.entry_date)


def archive(case, patch):
    from apps.makerspaces import archive_requests
    from apps.makerspaces.models import MakerspaceArchiveRequest
    from rest_framework.exceptions import APIException
    from tests.makerspaces.test_archive_requests import manager, space
    patch.setattr(archive_requests, "schedule_created", lambda _pk: None)
    makerspace = space("r32b-arch-" + uuid4().hex[:8])
    first_manager = manager(makerspace, "r32b-arch-1-" + uuid4().hex[:8])
    second_manager = manager(makerspace, "r32b-arch-2-" + uuid4().hex[:8])
    freeze(patch, case.now)
    first = archive_requests.create(makerspace, first_manager, "First reason")
    archive_requests.withdraw(first, first_manager)
    MakerspaceArchiveRequest.objects.filter(pk=first.pk).update(requested_at=case.now - archive_requests.COOLDOWN + EDGE)
    with pytest.raises(APIException) as caught:
        archive_requests.create(makerspace, second_manager, "Second reason")
    assert caught.value.detail["code"] == "archive_request_cooldown", case.name
    MakerspaceArchiveRequest.objects.filter(pk=first.pk).update(requested_at=case.now - archive_requests.COOLDOWN)
    assert archive_requests.create(makerspace, second_manager, "Second reason").pk, case.name


def print_requests(case, patch):
    from apps.machines.models import MachineServiceRequest
    from apps.machines.models_service_requests import ServiceQueue
    from apps.machines.printer_capabilities import resolve_global_printer_type
    from apps.makerspaces import limits_usage
    world = mk_world(case)
    printer = resolve_global_printer_type()
    assert printer is not None, "the built-in printer type is seeded by migration"
    queue = fill(ServiceQueue, world.ctx, makerspace=world.space, machine_type=printer, name="Prints " + uuid4().hex[:6])
    freeze_module(patch, limits_usage, case.now)
    start = datetime(case.now.year, case.now.month, 1, tzinfo=UTC)
    following = datetime(start.year + (start.month == 12), start.month % 12 + 1, 1, tzinfo=UTC)
    for at in (start - EDGE, start, following - EDGE, following):
        stamp(fill(MachineServiceRequest, world.ctx, makerspace=world.space, queue=queue, member=world.member), created_at=at)
    assert limits_usage._print_requests(world.space) == 2, case.name


def warranty_report(case, patch):
    from django.urls import reverse
    from rest_framework.test import APIClient

    from apps.inventory.models import InventoryAsset, InventoryProduct
    from apps.makerspaces import local_time
    from apps.warranty.models import Warranty
    world = mk_world(case)
    product = InventoryProduct.objects.create(makerspace=world.space, name="Drill " + uuid4().hex[:6], tracking_mode="individual")
    asset = InventoryAsset.objects.create(makerspace=world.space, product=product, asset_tag="R32B-" + uuid4().hex[:6])
    Warranty.objects.create(makerspace=world.space, asset=asset, vendor_name="Supplier", warranty_expires_on=case.date)
    client = APIClient()
    client.force_authenticate(world.actor)
    url = reverse("admin-makerspace-warranties", kwargs={"makerspace_id": world.space.pk})
    end = case.bounds[1]
    for at, listed in ((end - EDGE, 0), (end, 1)):
        freeze(patch, at)
        freeze_module(patch, local_time, at)
        response = client.get(url, {"status": "expired"})
        assert response.status_code == 200, (case.name, response.status_code, getattr(response, "data", None))
        assert response.data["count"] == listed, (case.name, at, response.data["count"])


CASES = {
    key("warranty.views_report", "MakerspaceWarrantyReportView.get"): warranty_report,
    key("makerspaces.limits_usage", "_print_requests"): print_requests,
    key("procurement.services_bought", "mark_bought"): bought,
    key("makerspaces.archive_requests", "create"): archive,
}
DATABASE_CASES = set(CASES)
