"""GAP-MEMBER2C (decisions 1169, 1174): the four notification admin routes in their closed state, an archived space.

An archived makerspace is out of service and nothing is written. The routes that resolve the space through
`servable_queryset()` (rules, recipient rules) answer it exactly like an unknown id, 404. The two that call
`require_action` first (recipients, destination secret rotation) get `rbac.can() == False` for an archived space, so
they refuse 403 before the lookup; an unknown id is still 404. Both are pinned exactly.
"""
import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from tests.r2_superadmin_local.helpers import api, superadmin
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db
MISSING = 987654
ROUTES = (
    ("patch", "notification-recipients", {"recipients": []}, 403),
    ("patch", "notification-rules", {}, 404),
    ("put", "notification-recipient-rules", {}, 404),
    ("post", "notification-destinations/1/rotate-secret", {}, 403),
)


@pytest.mark.parametrize("method,path,body,archived_status", ROUTES)
def test_an_archived_space_refuses_every_notification_write_and_writes_nothing(method, path, body, archived_status):
    space = make_space("gm2c-notify")
    client = api(superadmin("gm2c-notify-root"))
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    before = AuditLog.objects.count()
    closed = getattr(client, method)(f"/api/v1/admin/makerspace/{space.pk}/{path}", body, format="json")
    missing = getattr(client, method)(f"/api/v1/admin/makerspace/{MISSING}/{path}", body, format="json")
    assert closed.status_code == archived_status
    assert missing.status_code == 404
    assert AuditLog.objects.count() == before
