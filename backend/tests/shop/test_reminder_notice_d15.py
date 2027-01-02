"""The pickup reminder sweep reaches its notice, once."""
from datetime import timedelta
from unittest.mock import patch

import pytest

from apps.shop.models import ShopOrder
from apps.shop.tasks import remind

from .test_reminder_timeliness import paid_order

pytestmark = pytest.mark.django_db


def test_a_due_reminder_tells_the_buyer_once(django_capture_on_commit_callbacks):
    _space, order = paid_order("shop-remind-notice", timedelta(days=3, hours=1))
    ShopOrder.objects.filter(pk=order.pk).update(buyer=None, guest_email="guest@example.test")
    with patch("apps.shop.notices.direct_mail_unless_routed") as mail:
        with django_capture_on_commit_callbacks(execute=True):
            assert remind(order.pk) is True
            assert remind(order.pk) is False
    assert [(call.kwargs["event"], call.kwargs["to_email"]) for call in mail.call_args_list] == [
        ("shop_order_reminder", "guest@example.test")]
