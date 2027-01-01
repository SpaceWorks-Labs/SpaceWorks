"""D11: who is turned away from the personal-data, guest, card and stocktake writes, and what the answer says."""
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from tests.accounts.account_factories import make_staff
from tests.return_helpers import authenticated_client, make_space, make_user

pytestmark = pytest.mark.django_db
MISSING = 2_000_000_000
MISSING_UUID = "00000000-0000-0000-0000-000000000000"


def _in_space(*rest):
    return lambda space: [space.pk, *rest]


def _plain(*values):
    return lambda _space: list(values)


def _card_batch():
    return {"operation_id": str(uuid4()), "card_ids": [MISSING]}


SPACE_STAFF = {
    "admin-guest-invitation-withdraw": ("post", _in_space(MISSING)),
    "machine-materials": ("post", _in_space()),
    "admin-machine-service-public-printer-queue": ("post", _in_space()),
    "admin-member-data-export": ("post", _in_space(MISSING)),
    "admin-member-data-export-download": ("post", _in_space(MISSING, MISSING_UUID)),
    "admin-member-erasure-record": ("post", _in_space(MISSING)),
    "admin-minor-guardian-link": ("post", _in_space(MISSING)),
    "admin-walk-in-account-link": ("post", _in_space(MISSING)),
}
OTHERS = {
    "admin-member-card-print-face": ("post", _plain(MISSING)),
    "admin-staff-card-print-face": ("post", _plain(MISSING)),
    "hardware_requests:request-declare-lost": ("post", _plain(MISSING)),
    "admin-bookable-space-reactivate": ("post", _plain(MISSING)),
    "stocktake-cancel": ("post", _plain(MISSING)),
    "stocktake-count-line-delete": ("delete", _plain(MISSING, MISSING)),
    "member-event-registration-answers": ("patch", _in_space(MISSING)),
    "member-ticket-transfer": ("delete", _in_space(MISSING)),
    "member-guardian-consents": ("post", _in_space()),
    "member-guardian-leave": ("post", _in_space(MISSING)),
    "member-guest-invitation-accept": ("post", _in_space(MISSING)),
    "member-sponsored-invite-withdraw": ("post", _in_space()),
    "member-project-pending-invite": ("delete", _plain(MISSING, MISSING)),
    "auth-email-change": ("post", _plain()),
    "auth-email-change-confirm": ("post", _plain()),
}
ROUTES = {**SPACE_STAFF, **OTHERS}
BODIES = {
    "admin-member-card-print-face": _card_batch,
    "admin-staff-card-print-face": _card_batch,
    "member-guardian-consents": lambda: {"token": "not-a-link"},
    "member-sponsored-invite-withdraw": lambda: {"email": "private-guest@example.test"},
    "auth-email-change": lambda: {"email": "private-new@example.test"},
    "auth-email-change-confirm": lambda: {"token": "not-a-link"},
}
PUBLIC = ("auth-walk-in-contact-confirm", "public-hosting-request-resend-confirmation")


def _send(client, name, space):
    method, args = ROUTES[name]
    body = BODIES.get(name, dict)()
    return getattr(client, method)(reverse(name, args=args(space)), body, format="json")


@pytest.mark.parametrize("name", ROUTES)
def test_signed_out_is_refused_and_nothing_is_written(name):
    cache.clear()
    space = make_space("d11-signed-out")
    before = AuditLog.objects.count()
    answer = _send(APIClient(), name, space)
    assert answer.status_code == 401, (answer.status_code, getattr(answer, "data", None))
    assert AuditLog.objects.count() == before


@pytest.mark.parametrize("name", ROUTES)
def test_a_stranger_is_refused_and_learns_nothing(name):
    cache.clear()
    space = make_space("d11-stranger")
    stranger = make_user("d11-stranger-person", access_status="active")
    before = AuditLog.objects.filter(makerspace=space).count()
    answer = _send(authenticated_client(stranger), name, space)
    if name == "auth-email-change":
        # The caller's own account, in no space: a stranger to the space is its rightful owner, so what refuses
        # here is that this run has no mail set up.
        assert (answer.status_code, answer.data["code"]) == (503, "email_unavailable")
    else:
        assert answer.status_code in (400, 403, 404), (answer.status_code, getattr(answer, "data", None))
    assert "private-" not in str(getattr(answer, "data", ""))
    assert AuditLog.objects.filter(makerspace=space).count() == before


@pytest.mark.parametrize("name", SPACE_STAFF)
def test_a_manager_of_another_space_is_refused(name):
    cache.clear()
    space, elsewhere = make_space("d11-target"), make_space("d11-elsewhere")
    manager = make_staff(elsewhere, username="d11-other-manager", access_status="active")
    before = AuditLog.objects.filter(makerspace=space).count()
    answer = _send(authenticated_client(manager), name, space)
    assert answer.status_code in (403, 404), (answer.status_code, getattr(answer, "data", None))
    assert AuditLog.objects.filter(makerspace=space).count() == before


@pytest.mark.parametrize("name", PUBLIC)
def test_a_link_that_was_never_sent_changes_nothing(name):
    cache.clear()
    before = AuditLog.objects.count()
    answer = APIClient().post(reverse(name), {"token": "not-a-link"}, format="json")
    assert answer.status_code in (202, 400, 404), (answer.status_code, getattr(answer, "data", None))
    assert "@" not in str(getattr(answer, "data", ""))
    assert AuditLog.objects.count() == before
