"""backend-B18 suspicion: a frozen space's grants cannot fill every expiry-notice batch."""
from contextlib import contextmanager
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.machines import access_grants_services
from tests.machines.test_induction_supervised_l3a import _member, _world

pytestmark = pytest.mark.django_db


def test_a_frozen_spaces_grants_do_not_fill_every_expiry_batch(monkeypatch):
    from apps.machines import notifications_machine_access as notices
    from apps.tenant_migration import gate_runtime
    frozen, live = _world("b18-frozen"), _world("b18-live")
    for w in (frozen, live):
        member, _ = _member(w.space, f"{w.space.slug}-member")
        access_grants_services.grant_access(w.manager, w.space, member, machine=w.machine,
                                            expires_at=timezone.now() + timedelta(days=2))

    @contextmanager
    def gate(space_id, **kwargs):
        yield space_id != frozen.space.pk

    monkeypatch.setattr(gate_runtime, "fanout_tenant_write", gate)
    monkeypatch.setattr(notices, "BATCH", 1)
    monkeypatch.setattr(notices, "notify_access", lambda grant, event: None)
    assert notices.notify_expiring() == 1
