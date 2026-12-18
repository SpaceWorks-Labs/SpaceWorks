"""GAP-MEMBER2C (decisions 1169, 1174): delivery-log retry and email-suppression delete in each role.

Real rows in space A. Every refused caller leaves them untouched and audits nothing:

* anonymous 401; an Inventory Manager of the SAME space (staff without `manage_makerspace`) 403; a plain member and
  another space's manager 404 with the body of an unknown id (foreign == missing);
* a suppression that was already removed is 404 the second time, with one `email.unsuppressed` row.
"""
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.integrations.models import NotificationDeliveryLog
from apps.integrations.models_suppression import EmailSuppression
from tests.accounts.account_factories import make_membership
from tests.fixed_roles.helpers import assign_builtin_roles
from tests.return_helpers import authenticated_client, make_space, make_user

pytestmark = pytest.mark.django_db
MISSING = 987654


def _staff(space, role, name):
    user = make_user(name, access_status=User.AccessStatus.ACTIVE, account_kind="staff", staff_makerspace=space)
    assign_builtin_roles(user, space, role)
    return user


def _world(slug):
    space, elsewhere = make_space(slug), make_space(f"{slug}-b")
    member = make_user(f"{slug}-member", access_status=User.AccessStatus.ACTIVE)
    make_membership(member, space)
    callers = {
        "anonymous": APIClient(),
        "member": authenticated_client(member),
        "inventory": authenticated_client(_staff(space, "inventory_manager", f"{slug}-inv")),
        "foreign": authenticated_client(_staff(elsewhere, "space_manager", f"{slug}-foreign")),
    }
    return space, callers


def _check(responses, missing):
    assert responses["anonymous"].status_code == 401
    assert responses["inventory"].status_code == 403
    # a plain member and another space's manager hold no staff standing here: both answer exactly like an unknown id
    for who in ("member", "foreign"):
        assert (responses[who].status_code, responses[who].json()) == (missing.status_code, missing.json()) == (404, missing.json())


def test_delivery_log_retry_refuses_every_wrong_role_and_changes_nothing():
    space, callers = _world("gm2c-retry")
    log = NotificationDeliveryLog.objects.create(makerspace=space, channel="slack", feature="bookings", event="confirmed",
        text_body="Staff text", status="failed", error="notification_delivery_failed:TimeoutError")
    base = f"/api/v1/integrations/makerspace/{space.pk}/delivery-logs/channel"
    responses = {who: client.post(f"{base}/{log.pk}/retry", {"generation": 0}, format="json") for who, client in callers.items()}
    missing = callers["foreign"].post(f"{base}/{MISSING}/retry", {"generation": 0}, format="json")
    _check(responses, missing)
    log.refresh_from_db()
    assert (log.status, log.retry_generation) == ("failed", 0)
    assert not AuditLog.objects.filter(action="notification.delivery_requeued").exists()


def test_suppression_delete_refuses_every_wrong_role_and_a_second_delete_is_404():
    space, callers = _world("gm2c-suppress")
    row = EmailSuppression.objects.create(makerspace=space, address_hash="a" * 64, reason="complaint")
    base = f"/api/v1/integrations/makerspace/{space.pk}/email-suppressions"
    responses = {who: client.delete(f"{base}/{row.pk}") for who, client in callers.items()}
    _check(responses, callers["foreign"].delete(f"{base}/{MISSING}"))
    assert EmailSuppression.objects.filter(pk=row.pk).exists()
    assert not AuditLog.objects.filter(action="email.unsuppressed").exists()
    owner = authenticated_client(_staff(space, "space_manager", "gm2c-suppress-owner"))
    assert owner.delete(f"{base}/{row.pk}").status_code == 204
    assert owner.delete(f"{base}/{row.pk}").status_code == 404
    assert AuditLog.objects.filter(action="email.unsuppressed").count() == 1
