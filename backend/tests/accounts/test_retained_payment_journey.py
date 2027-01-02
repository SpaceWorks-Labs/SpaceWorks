"""A settled payment outlives both the payer's account and the space it was paid to (security summary, money row)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts import account_deletion as service
from apps.accounts.account_purge import purge_deleted_accounts
from apps.accounts.models import User
from apps.makerspaces.archive_requests import direct_archive
from apps.payments.models import Payment
from tests.accounts import deletion_factories as make
from tests.accounts.test_account_deletion import actor, proven  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_payments]


def _facts(pk):
    return Payment.objects.filter(pk=pk).values_list("member_id", "makerspace_id", "amount", "currency", "status").get()


def test_account_deletion_and_archive_keep_the_settled_payment(actor):  # noqa: F811
    space = make.space()
    charge = make.payment(actor, space, status="paid_online")
    kept = _facts(charge.pk)
    service.request_deletion(proven(actor))
    User.objects.filter(pk=actor.pk).update(deletion_purge_after=timezone.now() - timedelta(days=1))
    assert purge_deleted_accounts()["purged"] == 1
    actor.refresh_from_db()
    assert actor.account_purged_at and actor.email == ""
    assert _facts(charge.pk) == kept
    operator = User.objects.create_user(username="journey-operator", role=User.Role.SUPERADMIN, is_superuser=True,
                                        is_staff=True)
    direct_archive(space, operator)
    space.refresh_from_db()
    assert space.archived_at
    assert _facts(charge.pk) == kept
