"""One account, alert or window that fails never keeps a scheduled account job from the ones behind it."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.accounts import pii_access, security_alert_delivery
from apps.accounts.models import PlatformPiiAccessGrant, SecurityAlert, User
from apps.accounts.saved_details import lifecycle
from apps.accounts.saved_details.models import AccountSavedDetailsExportJob, SavedDetailUpdateIntent
from apps.encryption.account_write_fence import account_write
from apps.operations import sweep_isolation
from tests.accounts.login_risk_helpers import person

pytestmark = pytest.mark.django_db


def _fail_for(monkeypatch, module, name, broken, *, of):
    """`module.name` raises when `of(its arguments)` is the broken row."""
    real = getattr(module, name)

    def call(*args, **kwargs):
        if of(args, kwargs) == broken:
            raise RuntimeError("broken row")
        return real(*args, **kwargs)

    monkeypatch.setattr(module, name, call)


@pytest.mark.parametrize("kind", ["export", "intent"])
def test_an_expired_row_that_fails_does_not_hold_up_the_others(owner, monkeypatch, kind):
    past = timezone.now() - timedelta(minutes=1)
    if kind == "export":
        rows = [AccountSavedDetailsExportJob.objects.create(user=owner, object_key=f"export-{number}", expires_at=past)
                for number in range(3)]
        run, done = lifecycle.expire_exports, "expired"
    else:
        with account_write(owner.pk):  # only an ended one may be saved with no payload
            rows = [SavedDetailUpdateIntent.objects.create(
                id=uuid4(), user=owner, operation_uuid=uuid4(), event_id=1, subject_kind="registration", subject_id=1,
                key_version=1, key_epoch=1, state="failed", expires_at=past) for _ in range(3)]
        SavedDetailUpdateIntent.objects.update(state="pending")
        run, done = lifecycle.expire_intents_and_receipts, "failed"
    broken = sorted(rows, key=lambda row: row.pk)[1]
    broken.refresh_from_db()
    before = broken.state
    _fail_for(monkeypatch, lifecycle, "record", broken.pk, of=lambda args, kwargs: kwargs["target"].pk)

    with sweep_isolation.collect() as failures:
        run()

    assert failures.count == 1
    for row in rows:
        row.refresh_from_db()
        assert row.state == (before if row.pk == broken.pk else done)


def test_a_security_alert_that_fails_every_time_does_not_fill_the_limited_run(monkeypatch):
    user = person("alert-turns")
    alerts = [SecurityAlert.objects.create(
        user=user, kind="new_device", nonce_digest=letter * 64, sent_at=timezone.now(),
        expires_at=timezone.now() + timedelta(days=1)) for letter in "abc"]
    broken, *others = sorted(alert.pk for alert in alerts)
    served = []

    def deliver(pk):
        if pk == broken:
            raise RuntimeError("broken alert")
        served.append(pk)

    monkeypatch.setattr(security_alert_delivery, "deliver", deliver)
    with sweep_isolation.collect() as failures:
        for _run in range(3):
            security_alert_delivery.recover(limit=1)

    assert served == others
    assert failures.summary == "failed=1 job=accounts.security_alert_recovery first_error=RuntimeError"


def _lapsed_windows(opener):
    now = timezone.now()
    return [PlatformPiiAccessGrant.objects.create(
        actor=opener, subject=User.objects.create_user(username=f"window-{number}"), reason="a real reason here",
        opened_at=now - timedelta(hours=2), expires_at=now - timedelta(hours=1, minutes=-number)) for number in range(3)]


def test_a_window_that_cannot_be_closed_does_not_keep_the_others_open(monkeypatch):
    windows = _lapsed_windows(person("window-opener"))
    _fail_for(monkeypatch, pii_access, "_close", windows[1].pk, of=lambda args, kwargs: args[0].pk)

    with sweep_isolation.collect() as failures:
        assert pii_access.sweep_expired(limit=500) == 2

    assert failures.count == 1
    assert list(PlatformPiiAccessGrant.objects.filter(closed_at=None).values_list("pk", flat=True)) == [windows[1].pk]
    with pytest.raises(RuntimeError):  # a superadmin's own request still hears about it
        pii_access.sweep_expired()
