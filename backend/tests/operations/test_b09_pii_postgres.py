"""backend-B09 F1 end to end: a superadmin without a PII window reads no borrower identity (PostgreSQL)."""
import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.accounts.pii_access import open_grant
from apps.accounts.pii_presentation import MASK
from apps.hardware_requests.models import RequesterAccountability
from tests.operations.test_anonymous_requester_isolation import _issued_request, _member, _product, _space
from tests.accounts.superadmin_parity_helpers import PLATFORM_ORIGIN, bearer

pytestmark = pytest.mark.django_db


def test_ledger_exports_and_accountability_mask_until_a_window_is_open(settings):
    settings.PLATFORM_STAFF_ORIGINS = [PLATFORM_ORIGIN]
    space = _space("b09-pii")
    member = _member("b09-borrower")
    member.access_status, member.restriction_reason = User.AccessStatus.RESTRICTED, "Zeta reason"
    member.save(update_fields=["access_status", "restriction_reason"])
    request = _issued_request(space, _product(space), member, name="Qzv Holder")
    RequesterAccountability.objects.create(
        makerspace=space, requester=member, request=request, issue_type="damaged", quantity=1,
        created_by=member)
    platform = User.objects.create_superuser("b09-platform", email="platform@example.test")
    client = bearer(platform, origin=PLATFORM_ORIGIN)
    urls = [reverse("ledger", kwargs={"makerspace_id": space.pk}), reverse("ledger-aggregate"),
            reverse("ledger-export", kwargs={"makerspace_id": space.pk}) + "?format=csv",
            reverse("ledger-export-aggregate") + "?format=csv",
            reverse("accountability-dashboard", kwargs={"makerspace_id": space.pk})]

    for url in urls:
        response = client.get(url)
        assert response.status_code == 200, url
        body = response.content.decode()
        for secret in ("Qzv Holder", "b09-borrower", "Zeta reason"):
            assert secret not in body, url
    assert client.get(urls[0] + "?search=Qzv").json()["count"] == 0

    open_grant(platform, space, "Checking an overdue loan with the space.")
    client = bearer(User.objects.get(pk=platform.pk), origin=PLATFORM_ORIGIN)
    assert "Qzv Holder" in client.get(urls[0] + "?search=Qzv").content.decode()
    assert "Qzv Holder" in client.get(urls[2]).content.decode()
    assert "Zeta reason" in client.get(urls[4]).content.decode()
