import pytest
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.integrations.models_contract import NotificationEnvelope
from apps.notifications.broadcasts import send_broadcast
from apps.notifications.models import Notification
from apps.notifications.models_broadcasts import MemberBroadcast
from tests.notifications.test_broadcasts import world

pytestmark = pytest.mark.django_db


def test_superadmin_cannot_send_member_broadcast_to_archived_space():
    space, _, _ = world("fp2-broadcast-archived")
    actor = User.objects.create_superuser(
        username="fp2-broadcast-root", email="fp2-broadcast-root@example.test", role="superadmin",
    )
    space.archived_at = timezone.now()
    space.save(update_fields=["archived_at"])
    audits = AuditLog.objects.filter(makerspace=space)
    audit_count = audits.count()

    with pytest.raises(PermissionDenied) as exc:
        send_broadcast(space, actor=actor, title="Room change", body="Meet in the annex.")

    assert (exc.value.status_code, exc.value.get_codes()) == (403, "permission_denied")
    assert not MemberBroadcast.objects.filter(makerspace=space).exists()
    assert not Notification.objects.filter(makerspace=space).exists()
    assert not NotificationEnvelope.objects.filter(makerspace=space, source_kind="membership.broadcast").exists()
    assert audits.count() == audit_count
