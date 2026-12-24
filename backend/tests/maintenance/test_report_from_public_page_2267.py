"""Decision 2267 (journeys-leads-2 F9): report from the item's or machine's own page, without knowing a loan number."""
import pytest
from rest_framework.exceptions import ValidationError

from apps.maintenance.repairs import reporting, views_member
from apps.maintenance.repairs.serializers_actions import IssueReportCreateSerializer, PublicIssueReportCreateSerializer

WORDS = {"title": "Handle is loose"}
GUEST = {**WORDS, "contact_name": "Pat", "contact_email": "pat@example.test", "email_code": "752903"}


@pytest.mark.parametrize("serializer, base", [(IssueReportCreateSerializer, WORDS), (PublicIssueReportCreateSerializer, GUEST)])
@pytest.mark.parametrize("source, accepted", [
    ({"product_id": 4}, True), ({"machine_id": 4}, True), ({"loan_id": 4, "product_id": 5}, True),
    ({}, False), ({"product_id": 4, "asset_id": 5}, False), ({"machine_id": 4, "loan_id": 5}, False),
])
def test_one_source_is_needed_and_the_page_itself_is_one(serializer, base, source, accepted):
    assert serializer(data={**base, **source}).is_valid() is accepted


def test_the_page_is_matched_to_the_person_who_used_the_thing(monkeypatch):
    seen = []
    monkeypatch.setattr(reporting, "item_subject", lambda *a, **kw: seen.append(("item", a[1], kw)) or (1, 2, 3))
    monkeypatch.setattr(reporting, "booked_machine_subject", lambda *a, **kw: seen.append(("booked", a[1], kw)) or (1, 2, 3))
    monkeypatch.setattr(reporting, "machine_subject", lambda *a, **kw: seen.append(("member", a[1], kw)) or (1, 2, 3))
    assert views_member.report_subject(None, {"product_id": 7}, email_key="k", email="p@x.test")[0] == "loan"
    assert views_member.report_subject(None, {"machine_id": 8}, email_key="k", email="p@x.test")[0] == "booking"
    assert views_member.report_subject(None, {"machine_id": 9}, member="m")[0] == "machine"
    assert seen == [("item", 7, {"member": None, "email_key": "k"}), ("booked", 8, {"email": "p@x.test"}),
                    ("member", 9, {"member": "m"})]


@pytest.mark.django_db
@pytest.mark.parametrize("source", ["loan", "booking"])
def test_a_guest_reports_from_the_page_and_only_what_they_used(source):
    from django.urls import reverse
    from rest_framework.test import APIClient

    from apps.maintenance.models import IssueReport
    from tests.maintenance.report_world_cx11b_g3 import otp
    from tests.maintenance.test_public_reporting_routes_cx11b_g3 import contact_world

    w = contact_world(source, False)
    w.space.enabled_features = sorted({*w.space.enabled_features, "machines.issue_reporting"})
    w.space.enabled_modules = sorted({*w.space.enabled_modules, "machines"})
    w.space.save(update_fields=["enabled_features", "enabled_modules"])
    page = {"product_id": w.product.pk}
    if source == "booking":
        w.room.machine = w.machine
        w.room.save(update_fields=["machine"])
        page = {"machine_id": w.machine.pk}
    body = {**{k: v for k, v in w.body.items() if k not in w.link}, **page}
    url = reverse("public-issue-report", args=[w.space.slug])
    otp(w.space, "sam@example.test")
    stranger = APIClient().post(url, {**body, "contact_email": "sam@example.test"}, format="json")
    assert (stranger.status_code, stranger.data["code"]) == (403, "reporter_not_eligible")
    assert not IssueReport.objects.exists()
    filed = APIClient().post(url, body, format="json")
    assert filed.status_code == 201, filed.data
    row = IssueReport.objects.get()
    assert getattr(row, w.origin_field + "_id") == w.origin.pk
    assert (row.product_id, row.machine_id) == ((w.product.pk, None) if source == "loan" else (None, w.machine.pk))


def test_nobody_is_matched_without_an_account_or_a_proven_address():
    with pytest.raises(ValidationError):
        serializer = PublicIssueReportCreateSerializer(data=GUEST)
        serializer.is_valid(raise_exception=True)
