"""backend-B14 F8: every currency write path asks for the same confirmation. PostgreSQL."""

import pytest

from apps.audit.models import AuditLog
from apps.payments.models import MakerspacePaymentSettings
from tests.return_helpers import authenticated_client, make_member, make_space

pytestmark = pytest.mark.django_db


def priced_space(slug):
    space = make_space(slug)
    space.membership_dues_amount = 500
    space.save(update_fields=["membership_dues_amount"])
    return space, make_member(f"{slug}-manager", space)


@pytest.mark.parametrize("path,method", [("pricing/currency", "put"), ("profile", "patch")])
def test_currency_change_needs_confirmation_and_is_audited(path, method):
    space, manager = priced_space(f"b14-currency-{method}")
    send = getattr(authenticated_client(manager), method)
    url = f"/api/v1/admin/makerspace/{space.pk}/{path}"

    refused = send(url, {"default_currency": "usd"}, format="json")

    assert refused.status_code == 409
    assert refused.data["code"] == "currency_change_confirmation_required"
    assert [row["kind"] for row in refused.data["affected"]] == ["membership_dues"]
    assert not MakerspacePaymentSettings.objects.filter(makerspace=space, default_currency="usd").exists()

    accepted = send(url, {"default_currency": "usd", "confirm_reprice": True}, format="json")

    assert accepted.status_code == 200
    assert MakerspacePaymentSettings.objects.get(makerspace=space).default_currency == "usd"
    assert AuditLog.objects.filter(action="payment.currency_change_confirmed", makerspace=space).count() == 1
