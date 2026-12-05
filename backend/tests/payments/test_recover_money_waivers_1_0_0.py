"""RECOVER-MONEY (decision 1217): loan fee waiver revoke in the live and closed state, per role and per tenancy."""
import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.payments.models import LoanFeeWaiver
from tests.accounts.account_factories import make_staff
from tests.hardware_requests.test_loan_payments import quiet_storage_and_stripe  # noqa: F401
from tests.payments.account_helpers import make_payer
from tests.payments.pricing.helpers import client
from tests.payments.pricing.test_loan_fee_waivers import loan, url  # noqa: F401  (fixture + url builder)
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db
NOBODY = 987654


def _code(response):
    body = response.json() if response.content else {}
    return response.status_code, body.get("code") if isinstance(body, dict) else None


def test_waiver_revoke_by_state_role_and_tenancy(loan):  # noqa: F811
    space, staff, request = loan
    created = client(staff).post(url(space, request), {"components": ["rental"], "reason": "Goodwill"}, format="json")
    assert created.status_code == 201, created.content
    waiver = created.data["waiver"]["id"]
    revoke = url(space, request, f"/{waiver}/revoke")
    ghost = url(space, request, f"/{NOBODY}/revoke")
    body = {"reason": "Mistake"}
    events = make_staff(space, username="rcm-wv-ev", password="x", role_slug="event_manager")
    machines = make_staff(space, username="rcm-wv-mm", password="x", role_slug="machine_manager")
    payer, foreign = make_payer("rcm-wv-pay", space), make_staff(make_space("rcm-wv-o"), username="rcm-wv-f", password="x")
    audits = AuditLog.objects.count()
    seen = {"event_manager": _code(client(events).post(revoke, body, format="json")),
            "machine_manager": _code(client(machines).post(revoke, body, format="json")),
            "payer": _code(client(payer).post(revoke, body, format="json")),
            "signed out": _code(APIClient().post(revoke, body, format="json"))}
    assert seen == {"event_manager": (403, "permission_denied"), "machine_manager": (403, "permission_denied"),
                    "payer": (404, "not_found"), "signed out": (401, "not_authenticated")}, seen
    real, none = client(foreign).post(revoke, body, format="json"), client(foreign).post(ghost, body, format="json")
    assert (real.status_code, real.content) == (none.status_code, none.content) and _code(real) == (404, "not_found")
    assert AuditLog.objects.count() == audits
    assert _code(client(staff).post(ghost, body, format="json")) == (404, "not_found")  # the home control: a missing id

    live = client(staff).post(revoke, body, format="json")
    assert live.status_code == 201, live.content
    assert AuditLog.objects.filter(action="loan.fee_waiver_revoked").count() == 1

    # closed: a revoked waiver cannot be revoked again; nothing is written
    count = LoanFeeWaiver.objects.filter(request=request).count()
    again = client(staff).post(revoke, body, format="json")
    assert again.status_code == 409, again.content
    assert LoanFeeWaiver.objects.filter(request=request).count() == count
    assert AuditLog.objects.filter(action="loan.fee_waiver_revoked").count() == 1
