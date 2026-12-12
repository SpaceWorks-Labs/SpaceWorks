from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.notifications.models_inbox import NotificationInboxRow
from tests.fixed_roles.helpers import staff_account
from tests.notifications.test_inbox_conditions_246 import _space, _url
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def test_read_all_respects_family_visibility_and_recipient():
    space, other_space = _space("fp2-inbox"), _space("fp2-other-inbox")
    space.enabled_features = sorted(set(space.enabled_features) | {"notifications.inbox_snooze"})
    space.save(update_fields=["enabled_features"])
    recipient = staff_account(space, "fp2-recipient", "space_manager")
    other_user = staff_account(space, "fp2-other-user", "space_manager")
    client = authenticated_client(recipient)
    now = timezone.now()

    def row(*, target=recipient, tenant=space, event="shop_order_placed", **fields):
        return NotificationInboxRow.objects.create(
            makerspace=tenant, user=target, feature="payments", event=event, event_key=uuid4(),
            audience="staff", title=event, **fields,
        )

    visible = row()
    snoozed = row(snoozed_until=now + timedelta(days=1))
    archived = row(archived_on=now)
    payments = row(event="payment_received")
    foreign_user = row(target=other_user)
    foreign_space = row(tenant=other_space)

    filtered = client.get(_url(space), {"feature": "shop"})
    assert filtered.status_code == 200
    assert [item["id"] for item in filtered.data["results"]] == [visible.pk]
    unread = client.get(_url(space, "/unread-count"))
    assert unread.status_code == 200 and unread.data == {"count": 2}

    filtered_path = _url(space, "/read-all?feature=shop")
    response = client.post(filtered_path)
    assert response.status_code == 200 and response.data == {"updated": 1}
    repeated = client.post(filtered_path)
    assert repeated.status_code == 200 and repeated.data == {"updated": 0}
    ids = [item.pk for item in (visible, snoozed, archived, payments, foreign_user, foreign_space)]
    assert set(NotificationInboxRow.objects.filter(pk__in=ids, read_at__isnull=False).values_list("pk", flat=True)) == {visible.pk}

    unfiltered = client.post(_url(space, "/read-all"))
    assert unfiltered.status_code == 200 and unfiltered.data == {"updated": 1}
    for item in (snoozed, archived, foreign_user, foreign_space):
        item.refresh_from_db()
        assert item.read_at is None
    payments.refresh_from_db()
    assert payments.read_at is not None
    final = client.get(_url(space, "/unread-count"))
    assert final.status_code == 200 and final.data == {"count": 0}


def test_read_all_rejects_an_unknown_family_before_marking_rows():
    space = _space("fp2-invalid-inbox-family")
    recipient = staff_account(space, "fp2-invalid-recipient", "space_manager")
    row = NotificationInboxRow.objects.create(
        makerspace=space, user=recipient, feature="payments", event="payment_received",
        event_key=uuid4(), audience="staff", title="Payment",
    )
    response = authenticated_client(recipient).post(_url(space, "/read-all?feature=unknown"))
    assert response.status_code == 400
    assert [error.code for error in response.data["feature"]] == ["invalid_choice"]
    row.refresh_from_db()
    assert row.read_at is None


def test_read_all_preserves_module_and_space_refusals_before_query_validation():
    space = _space("fp2-inbox-off", notifications=False)
    other_space = _space("fp2-inbox-other")
    recipient = staff_account(space, "fp2-inbox-off-recipient", "space_manager")
    client = authenticated_client(recipient)
    disabled = client.post(_url(space, "/read-all?feature=unknown"))
    assert disabled.status_code == 404 and disabled.data["code"] == "module_disabled"
    hidden = client.post(_url(other_space, "/read-all?feature=unknown"))
    assert hidden.status_code == 404 and hidden.data["code"] == "not_found"
