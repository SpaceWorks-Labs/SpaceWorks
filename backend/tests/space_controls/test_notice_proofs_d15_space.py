"""D15 notice proof for `space_suspended` (catalogue key `platform.space_suspended`).

The real writer is `services_access.suspend`: it records the `space_control.suspended` receipt and the governance
source mails the space's current Space Managers (platform connection, never the tenant's own mail). The stored
event is `space_control_suspended`; the catalogue descriptor below ties that wire event to the key.
"""
import pytest
from django.core.exceptions import ValidationError

from apps.accounts.models import User
from apps.integrations.governance_notice_delivery import SOURCE, queue
from apps.integrations.models import EmailLog
from apps.integrations.notification_catalog_governance import descriptor
from apps.space_controls.errors import SpaceControlConflict
from apps.space_controls.services_access import suspend
from tests.makerspaces.l4_helpers import space_with_manager
from tests.return_helpers import make_member

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_platform]


def test_space_suspended_mails_exactly_the_space_managers_once_and_a_refused_or_repeated_suspend_adds_none(
        monkeypatch):
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", lambda *_: None)
    key = "space_suspended"
    assert descriptor("platform." + key)["event"] == "space_control_suspended"
    root = User.objects.create_superuser(username="d15-susp-root", role="superadmin", email="root@example.test")
    space, manager = space_with_manager("d15-susp")
    second = make_member("d15-susp-second", space)
    _, foreign_manager = space_with_manager("d15-susp-foreign")
    logs = EmailLog.objects.filter(source_kind=SOURCE, event="space_control_suspended")
    with pytest.raises(ValidationError):  # a space manager is not a platform superadmin
        suspend(manager, space.pk, "not the operator at all")
    assert logs.count() == 0
    suspend(root, space.pk, "private suspension explanation")
    assert logs.count() == 2
    assert set(logs.values_list("recipient_id", flat=True)) == {manager.pk, second.pk}
    assert set(logs.values_list("makerspace_id", flat=True)) == {None}
    assert set(logs.values_list("connection_kind", flat=True)) == {"platform"}
    assert not logs.filter(recipient=foreign_manager).exists() and not logs.filter(recipient=root).exists()
    with pytest.raises(SpaceControlConflict):  # already paused: refused, nothing queued
        suspend(root, space.pk, "private suspension explanation")
    assert logs.count() == 2
    queue(space, "space_control_suspended")  # a replay of the committed receipt dedupes
    assert logs.count() == 2
