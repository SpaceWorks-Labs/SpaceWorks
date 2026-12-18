"""An IP block and its audit record share a transaction."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts import ip_guard, ip_rule_edits, ip_rules
from apps.accounts.models import IPAutoBlock
from apps.audit import services as audit
from apps.audit.models import AuditLog


@pytest.mark.django_db
def test_expired_block_renewal_returns_the_new_deadline_and_audits_once():
    source = ip_guard.ClientSource(ip_rules.parse_address("203.0.113.91"), True)
    previous = IPAutoBlock.objects.create(ip_key=source.key, network=source.network,
                                          blocked_until=timezone.now() - timedelta(seconds=1))

    renewed = ip_guard.block(source)
    previous.refresh_from_db()

    assert renewed.blocked_until == previous.blocked_until > timezone.now()
    assert ip_guard.block(source).blocked_until == renewed.blocked_until
    assert AuditLog.objects.filter(action="auth.ip_auto_blocked", meta__ip_key=source.key).count() == 1


@pytest.mark.django_db
def test_auto_block_rolls_back_when_its_audit_write_fails(monkeypatch):
    source = ip_guard.ClientSource(ip_rules.parse_address("203.0.113.92"), True)

    def fail(*args, **kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(audit, "record", fail)

    with pytest.raises(RuntimeError, match="audit unavailable"):
        ip_guard.block(source)

    assert not IPAutoBlock.objects.filter(ip_key=source.key).exists()


@pytest.mark.django_db
def test_unblocking_a_stale_selection_records_only_one_audit_row():
    source = ip_guard.ClientSource(ip_rules.parse_address("203.0.113.93"), True)
    row = IPAutoBlock.objects.create(ip_key=source.key, network=source.network,
                                     blocked_until=timezone.now() + timedelta(minutes=1))

    assert ip_rule_edits.unblock(None, [row]) == 1
    assert ip_rule_edits.unblock(None, [row]) == 0
    assert not IPAutoBlock.objects.filter(ip_key=source.key).exists()
    assert AuditLog.objects.filter(action="auth.ip_unblocked", meta__ip_key=source.key).count() == 1


@pytest.mark.django_db
def test_rule_change_invalidates_cache_again_at_commit(django_capture_on_commit_callbacks):
    ip_rules.cache.set(ip_rules.CACHE_KEY, ["old"])

    with django_capture_on_commit_callbacks(execute=True):
        ip_rules._rule_changed("default")
        assert ip_rules.cache.get(ip_rules.CACHE_KEY) is None
        ip_rules.cache.set(ip_rules.CACHE_KEY, ["old"])

    assert ip_rules.cache.get(ip_rules.CACHE_KEY) is None
