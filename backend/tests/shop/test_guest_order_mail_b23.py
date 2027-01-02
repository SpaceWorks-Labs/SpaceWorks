"""A guest buyer's order mail really leaves, and its body is never stored (backend-B23 r2 F1)."""
from unittest import mock

import pytest

from apps.integrations.models import EmailLog

from .helpers import client, line, manager, product, shop_space

pytestmark = pytest.mark.django_db


def test_a_guest_order_sends_one_mail_with_its_status_link(settings, mailoutbox, django_capture_on_commit_callbacks):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space = shop_space("b23-mail", "shop.online", "shop.guest_checkout")
    _row, variant = product(space, manager(space))
    with mock.patch("apps.hardware_requests.contact_verification.consume_code"), \
            django_capture_on_commit_callbacks(execute=True):
        placed = client(None).post(
            f"/api/v1/public/m/{space.slug}/shop/orders/",
            {"lines": [line(variant)], "guest_name": "Gee", "guest_email": "g@example.test", "email_code": "123456"},
            format="json")
    assert placed.status_code == 201, placed.content
    row = EmailLog.objects.get(makerspace=space, event="shop_order_placed")
    assert (row.to_email, row.text_body, row.status) == ("g@example.test", "", "sent")
    (message,) = [mail for mail in mailoutbox if mail.to == ["g@example.test"]]
    assert "shop/order" in message.body
