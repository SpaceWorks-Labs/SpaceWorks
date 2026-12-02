"""The problem-report queue is a standard DRF page (24 per page, oldest first), still tenant-scoped."""
import pytest

from apps.boxes.models import QrCode
from apps.hardware_requests.models import PublicProblemReport
from apps.hardware_requests.self_checkout_issue import checkout_tool
from apps.hardware_requests.self_checkout_returns import return_tool
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_lending]


def test_queue_is_a_drf_page_oldest_first_resolved_excluded_and_other_spaces_absent(monkeypatch):
    space, client, actor, product, issue, returned = handout_world(False, monkeypatch)
    space.enabled_modules = sorted(set(space.enabled_modules) | {"reports"})
    space.save(update_fields=["enabled_modules"])
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    checkout_tool(space, actor, qr.payload, evidence_id=issue.pk)
    loan = return_tool(space, actor, qr.payload, evidence_id=returned.pk, remark="Returned")
    made = [PublicProblemReport.objects.create(makerspace=space, loan=loan, request=loan.request,
                                               requester=actor, note=f"note {n}") for n in range(26)]
    PublicProblemReport.objects.filter(pk=made[0].pk).update(resolved_at=made[0].created_at)
    url = f"/api/v1/admin/makerspace/{space.pk}/problem-reports"

    first = client.get(url)
    assert first.status_code == 200, first.data
    assert set(first.data) == {"count", "next", "previous", "results"}
    assert first.data["count"] == 25 and len(first.data["results"]) == 24 and first.data["next"]
    assert [row["id"] for row in first.data["results"]] == [row.pk for row in made[1:25]]

    second = client.get(url, {"page": 2})
    assert second.status_code == 200
    assert [row["id"] for row in second.data["results"]] == [made[25].pk]
    assert second.data["next"] is None and second.data["previous"]

    foreign = make_space("problem-pagination-foreign")
    assert client.get(f"/api/v1/admin/makerspace/{foreign.pk}/problem-reports").status_code == 404  # decisions 733/1145
