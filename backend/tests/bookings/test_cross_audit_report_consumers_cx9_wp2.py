"""Booking report/export consumers enforce each capability and restore retained rows."""
import csv
from datetime import timedelta
from io import StringIO

import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.bookings.models import BookableSpace, Booking
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.booking_report_helpers import booking, filters, fixture

pytestmark = [pytest.mark.django_db, pytest.mark.area_bookings]
REPORTS = [("booking-resource-utilization", "bookings.analytics"),
    ("booking-resource-utilization-pdf", "bookings.utilization_pdf"),
    ("booking-resource-utilization-pdf", "bookings.analytics"),
    ("booking-reservations", "bookings.exports"), ("booking-answers", "bookings.exports")]
CASES = [(report, feature, key) for report, feature in REPORTS for key in (feature, "bookings", "reports")]


def retained():
    return [list(model.objects.order_by("pk").values()) for model in (BookableSpace, Booking, AuditLog)]


def admitted(response, report, surface, row, resource):
    assert response_pair(response) == (200, None), getattr(response, "data", None)
    assert response["Cache-Control"] == "private, no-store"
    if surface == "preview":
        records = response.data["typed_rows"]
        if report.startswith("booking-resource-utilization"):
            assert [(record["space_id"], record["booked"]) for record in records] == [(resource.pk, 1)]
        else:
            assert [record["booking_id"] for record in records] == [row.pk]
    elif report.endswith("-pdf"):
        assert response["Content-Type"] == "application/pdf"
        assert response.content.startswith(b"%PDF-")
    else:
        _, content = response.content.decode().split("\r\n", 1)
        records = list(csv.DictReader(StringIO(content)))
        key = "space_id" if report == "booking-resource-utilization" else "booking_id"
        assert [int(record[key]) for record in records] == [resource.pk if key == "space_id" else row.pk]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("surface", ["preview", "export"])
@pytest.mark.parametrize("report,feature,key", CASES)
def test_each_booking_report_consumer_refuses_off_and_restores_same_retained_subject(native, surface, report, feature, key):
    tenant, actor, _, resource, *_ = fixture("wp2-report-consumer")
    row = booking(resource, custom_answers={"answers": [{"id": "q", "label": "Question", "value": "Answer"}]})
    caller = client_for(actor, tenant, native)
    route = "analytics-generic" if surface == "preview" else "report-export"
    url = reverse(route, args=[tenant.pk, report])
    query = {**filters(resource), "start": (row.starts_at - timedelta(days=1)).date().isoformat(),
        "end": (row.ends_at + timedelta(days=1)).date().isoformat()}
    if surface == "export":
        query["format"] = "pdf" if report.endswith("-pdf") else "csv"
    admitted(caller.get(url, query), report, surface, row, resource)
    before = retained()
    field = "enabled_features" if "." in key else "enabled_modules"
    original = list(getattr(tenant, field))
    setattr(tenant, field, [item for item in original if item != key])
    tenant.save(update_fields=[field])
    cache.clear()
    with no_domain_writes():
        refused = caller.get(url, query)
    assert response_pair(refused) == (404, "feature_disabled" if "." in key else "module_disabled")
    assert retained() == before
    setattr(tenant, field, original)
    tenant.save(update_fields=[field])
    cache.clear()
    admitted(caller.get(url, query), report, surface, row, resource)
    assert Booking.objects.filter(pk=row.pk).values().get() == before[1][0]
    action = "report.previewed" if surface == "preview" else "report.downloaded"
    assert AuditLog.objects.filter(makerspace=tenant, action=action).count() == 2
