"""The job settings request refuses quotes "above an amount" without the amount and changes nothing (line-web-04b-r6 F2)."""

from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.machines.models import MakerspaceMachineTypePolicy as Policy
from tests.machines.eta_helpers import world
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def test_quotes_above_an_amount_need_the_amount():
    lab = world("quote-above", machines=1)
    client = authenticated_client(lab.staff)
    url = f"/api/v1/admin/makerspaces/{lab.space.pk}/machine-types/{lab.kind.pk}/job-settings"
    changes = AuditLog.objects.filter(makerspace=lab.space, action="machine_type.job_settings_updated")

    refused = client.put(url, {"quote_mode": "above"}, format="json")
    assert refused.status_code == 400, refused.data
    assert refused.data["quote_above_amount"] == ["Enter the amount above which a job needs a quote."]
    assert not Policy.objects.filter(makerspace=lab.space, quote_mode="above").exists()
    assert not changes.exists()

    saved = client.put(url, {"quote_mode": "above", "quote_above_amount": "50.00"}, format="json")
    assert saved.status_code == 200, saved.data
    assert Decimal(saved.data["quote_above_amount"]) == Decimal("50")
    assert changes.count() == 1

    emptied = client.put(url, {"quote_above_amount": None}, format="json")
    assert emptied.status_code == 400, emptied.data
    policy = Policy.objects.get(makerspace=lab.space, machine_type=lab.kind)
    assert (policy.quote_mode, policy.quote_above_amount) == ("above", Decimal("50"))
    assert changes.count() == 1
