"""aud-security P2-F20: the cron secret counts only over HTTPS or from inside the deployment."""

import pytest
from django.test import RequestFactory

from apps.hardware_requests.cron_views import _secret_is_safe_in_transit


@pytest.mark.parametrize("extra, safe", [
    ({"REMOTE_ADDR": "172.18.0.9"}, True), ({"REMOTE_ADDR": "127.0.0.1"}, True),
    ({"REMOTE_ADDR": "8.8.8.8"}, False), ({"REMOTE_ADDR": "8.8.8.8", "secure": True}, True),
    ({"REMOTE_ADDR": "172.18.0.2", "HTTP_X_FORWARDED_FOR": "8.8.8.8"}, False),
    ({"REMOTE_ADDR": "172.18.0.2", "HTTP_X_FORWARDED_PROTO": "http"}, False), ({"REMOTE_ADDR": ""}, False),
])
def test_where_the_secret_may_come_from(settings, extra, safe):
    settings.SECURE_PROXY_SSL_HEADER = None
    assert _secret_is_safe_in_transit(RequestFactory().post("/", **extra)) is safe


def test_the_renewal_payment_photo_route_is_rate_limited():
    """P2-F16, the same class: a route that signs uploads for members carries the member upload limit."""
    from apps.makerspaces import views_renewal_self_service as views
    from apps.makerspaces.throttles import MemberImagePresignThrottle

    assert any(MemberImagePresignThrottle in getattr(view, "throttle_classes", ())
               for view in vars(views).values() if isinstance(view, type))
