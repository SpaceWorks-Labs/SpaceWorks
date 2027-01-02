"""backend-B24-r2 F6 (decision 2234): archiving cancels waiting chat, push, inbox and digest notices."""
from types import SimpleNamespace

import pytest

from apps.audit.models import AuditLog
from apps.integrations.models import NotificationDeliveryLog
from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
from apps.integrations.notification_tasks import sweep_notification_outbox
from apps.integrations.notification_wa_callback_apply import WHATSAPP_FALLBACK_PENDING
from apps.makerspaces import lifecycle_archive

from .helpers import control, member, space, superadmin

CHANNELS = ("telegram", "native_push", "in_app")


@pytest.mark.parametrize("step", ["archive", "unarchive"])
def test_notices_are_cancelled_while_the_space_is_live(monkeypatch, step):
    """A document closes through decide(), which refuses an archived space."""
    seen = []
    lab = SimpleNamespace(pk=7, archived_at=None, save=lambda **kwargs: None)
    monkeypatch.setattr("apps.space_controls.held_notices.cancel_held_notices",
                        lambda row, actor: seen.append(row.archived_at))
    monkeypatch.setattr("apps.space_controls.held_mail.cancel_held_mail", lambda row, actor: 0)
    monkeypatch.setattr("apps.space_controls.held_mail.close_unknown_mail", lambda row, actor: 0)
    monkeypatch.setattr(lifecycle_archive.audit, "record", lambda *args, **kwargs: None)
    followed = []  # the organization card design follows the spaces in use; it reads the database
    monkeypatch.setattr("apps.card_designs.org_default_home.follow_space_use", lambda actor, pk: followed.append(pk))
    if step == "archive":
        monkeypatch.setattr(lifecycle_archive, "is_servable", lambda row: True)
        monkeypatch.setattr(lifecycle_archive, "archive_impact", lambda row: {})
        lifecycle_archive._archive_locked(lab, None, archived_at="now")
        assert lab.archived_at == "now"
    else:
        from contextlib import nullcontext
        lab.archived_at = "now"
        monkeypatch.setattr(lifecycle_archive, "require_platform_superadmin", lambda actor: None)
        monkeypatch.setattr(lifecycle_archive.transaction, "atomic", nullcontext)
        # reads the database too: the other space the card may move between
        monkeypatch.setattr("apps.card_designs.org_default_locks.lock_for_use_change", lambda pk, *, in_use: None)
        monkeypatch.setattr(lifecycle_archive, "lock_makerspace", lambda pk, role: lab)
        monkeypatch.setattr("apps.tenant_migration.cutover.has_active_migrated_out_handoff", lambda pk: False)
        lifecycle_archive.unarchive(lab, None)
    assert seen == [None] and followed == [7]


def _envelope(lab, person, key, **extra):
    return NotificationEnvelope.objects.create(
        makerspace=lab, feature="hardware", stream="hardware", event="return_reminder", audience="requester",
        recipient=person, source_kind="test.notice", source_id="1", dedup_key=f"b24:{lab.pk}:{key}", **extra)


def _leg(envelope, channel, **extra):
    return NotificationDelivery.objects.create(makerspace_id=envelope.makerspace_id, envelope=envelope,
                                               channel=channel, target_key="t", provider=channel, **extra)


def _waiting(lab, person, prefix=""):
    legs = [_leg(_envelope(lab, person, prefix + channel), channel) for channel in CHANNELS]
    return legs, _envelope(lab, person, prefix + "digest", timing_policy="digest")


@pytest.mark.django_db
def test_waiting_notices_are_cancelled_and_never_sent(monkeypatch, django_capture_on_commit_callbacks):
    lab, other, root = space(), space("south-lab"), superadmin()
    person, neighbour = member(lab), member(other)
    legs, digest = _waiting(lab, person)
    failed = _leg(_envelope(lab, person, "failed"), "slack", state="failed", retryable=True)
    unknown = _leg(_envelope(lab, person, "unknown"), "discord", state="held", last_error="unknown_provider_outcome")
    fallback = _envelope(lab, person, "fallback", routing_snapshot={WHATSAPP_FALLBACK_PENDING: True, "keep": 1})
    room = NotificationDeliveryLog.objects.create(makerspace=lab, channel="telegram", status="pending")
    foreign, foreign_digest = _waiting(other, neighbour)
    with django_capture_on_commit_callbacks():
        assert control(root, lab, "archive", {}).status_code == 200
    for row in [*legs, failed]:
        row.refresh_from_db()
        assert (row.state, row.last_error, row.retryable) == ("skipped", "space_archived", False)
    unknown.refresh_from_db(), fallback.refresh_from_db(), room.refresh_from_db()
    assert (unknown.state, unknown.last_error) == ("held", "unknown_provider_outcome")
    assert fallback.routing_snapshot == {"keep": 1}
    assert (room.status, room.error) == ("skipped", "space_archived")
    entry = AuditLog.objects.get(makerspace=lab, action="space_control.held_notices_cancelled")
    assert entry.actor_id == root.pk and entry.meta["count"] == 8  # seven envelopes and one room message

    late, late_digest = _waiting(lab, person, "late-")
    with django_capture_on_commit_callbacks():
        assert control(root, lab, "unarchive", {}).status_code == 200
    assert not NotificationEnvelope.objects.filter(makerspace=lab, processed_at__isnull=True).exists()
    assert set(NotificationDelivery.objects.filter(pk__in=[row.pk for row in late]).values_list(
        "state", "last_error")) == {("skipped", "space_archived")}

    queued = []
    monkeypatch.setattr("apps.integrations.notification_tasks.deliver_envelope.delay", queued.append)
    sweep_notification_outbox()
    assert set(queued) == {row.envelope_id for row in foreign} | {foreign_digest.pk}
    assert set(NotificationDelivery.objects.filter(makerspace=other).values_list("state", flat=True)) == {"retrying"}


@pytest.mark.django_db(transaction=True)
def test_a_waiting_document_mail_closes_through_its_own_admission(monkeypatch):
    """The document intent ends as skipped, so a later pass has no permission to send."""
    from apps.space_controls import held_notices

    calls = []

    def decide(**values):
        calls.append(values["event"])
        value = values["perform"]() if values.get("perform") else None
        return SimpleNamespace(intent=SimpleNamespace(state="initial_pending"), value=value)

    monkeypatch.setattr("apps.integrations.document_email_state.decide", decide)
    lab, root = space(), superadmin()
    row = _envelope(lab, member(lab), "document")
    NotificationEnvelope.objects.filter(pk=row.pk).update(source_kind="payments.document", event="document_issued")
    from django.db import transaction
    with transaction.atomic():
        assert held_notices.cancel_held_notices(lab, root) == 1
    assert calls == ["inspect", "permanent", "complete"]
    row.refresh_from_db()
    assert row.processed_at is not None
