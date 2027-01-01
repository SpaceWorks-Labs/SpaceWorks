"""Fail-safe lifecycle notification fan-out."""

import logging
from dataclasses import dataclass, field
from uuid import uuid4

from django.db import transaction
from django.utils import timezone

from apps.encryption.events_admission import EventsAdmissionRequired
from apps.integrations.admitted_commit import on_commit_admitted
from apps.integrations import notification_rules
from apps.integrations.chat_templates import render_chat_text
from apps.integrations.dispatch import dispatch_email  # noqa: F401 - tests patch notify.dispatch_email
from .notify_legs import _lock_leg, _mark_leg, _send_email_leg
from apps.integrations.dispatch_channels import dispatch_channel
from apps.integrations.lifecycle_data import lifecycle_data
from apps.integrations.models import (
    EmailLog,
    NotificationChannel,
    NotificationDeliveryStatus,
    NotificationFeature,
)
from apps.integrations.notification_catalog import FEATURE_EVENTS, is_notification_enabled, receipt_email_default
from .notification_cloud_fanout import check as check_cloud_fanout, preflight as preflight_cloud_fanout
from .notification_cloud_fanout import UnsupportedFanout
from apps.operations.cloud_jobs.contracts import BudgetExpired, GuardLost

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmailDelivery:
    to_email: str
    subject: str
    text_body: str
    html_body: str = ""
    audience: str = "staff"
    target: str = ""
    stream: str = ""
    mute_event: str = ""
    persist_body: bool = True
    user_id: int | None = None
    source_kind: str = ""
    source_id: int | None = None
    source_metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class LifecyclePayload:
    text: str
    emails: tuple[EmailDelivery, ...] = ()
    # Scope resolved from the subject by build(); scoped destinations require a match.
    scope: object | None = None
    # Staff-audience template variables for an editable chat body. `None` means this
    # adapter has no editable chat wording yet and `text` is sent verbatim — which is
    # also what happens when a space has authored no ChatTemplate row.
    context: dict | None = None
    # Explicit domain IDs only; template contexts can contain contact fields and secrets.
    data: dict = field(default_factory=dict)
    staff_channels_enabled: bool = True
    inbox: tuple = ()
    # Internal source identity, separate from the public numeric-ID payload.
    source: dict = field(default_factory=dict)
    chat_text: str | None = None


@dataclass(frozen=True)
class NotificationResult:
    scheduled: bool
    delivered_counts: dict[str, int] = field(default_factory=dict)
    failed_counts: dict[str, int] = field(default_factory=dict)


def _increment(counts, channel):
    try:
        counts[channel] = counts.get(channel, 0) + 1
    except Exception:
        pass


def _email_muted(makerspace, delivery):
    if not delivery.stream or not delivery.mute_event:
        return False
    if delivery.audience == "requester" or delivery.target == "requester":
        return notification_rules.is_requester_muted(
            makerspace, delivery.stream, delivery.mute_event
        )
    if delivery.audience == "staff" and delivery.target:
        return notification_rules.role_muted(
            makerspace, delivery.stream, delivery.mute_event, delivery.target
        )
    return False


def _dispatch_email_delivery(makerspace, feature, feature_event, delivery, sync, delivered, failed, staff_ids,
                             envelope=None):
    from apps.notifications.preferences import mandatory_email
    mandatory = mandatory_email(delivery.stream, feature_event)
    if not mandatory and _email_muted(makerspace, delivery):
        return
    import hashlib
    leg = "email:" + hashlib.sha1(f"{delivery.audience}|{delivery.to_email.strip().casefold()}".encode()).hexdigest()[:20]
    try:
        check_cloud_fanout()
        with transaction.atomic():
            if not _lock_leg(envelope, makerspace, leg):
                return
            log = _send_email_leg(makerspace, feature, feature_event, delivery, sync, staff_ids, mandatory)
            _mark_leg(envelope, leg)
    except (BudgetExpired, GuardLost, UnsupportedFanout, EventsAdmissionRequired):
        raise
    except Exception:
        _increment(failed, NotificationChannel.EMAIL)
        logger.warning(
            "lifecycle_email_dispatch_failed",
            extra={"makerspace_id": getattr(makerspace, "pk", None)},
        )
        return
    if log.status == EmailLog.Status.SKIPPED:
        return
    target = failed if log.status == EmailLog.Status.FAILED else delivered
    _increment(target, NotificationChannel.EMAIL)


def _run_guarded(makerspace, feature, event, build, sync, occurred_at=None, event_key=None, envelope=None):
    delivered, failed = {}, {}
    try:
        payload = build()
        if payload.source:
            from .notification_lifecycle_source import eligible_source
            if not eligible_source(makerspace, feature, event, payload.source):
                return NotificationResult(False)
        preflight_cloud_fanout(makerspace, payload)
        data = lifecycle_data(payload.data)
        if payload.source:
            data["lifecycle_source"] = payload.source
        event_key = event_key or uuid4()
        data["occurred_at"] = occurred_at or timezone.now().isoformat()
        enabled = {
            channel: is_notification_enabled(makerspace, feature, channel)
            for channel in NotificationChannel.values
        }
        # Inbox failure is isolated so email/chat still deliver.
        if enabled[NotificationChannel.IN_APP]:
            try:
                from apps.notifications.inbox import write_matrix_inbox
                with transaction.atomic():
                    if _lock_leg(envelope, makerspace, "inbox"):
                        write_matrix_inbox(makerspace, feature, event, payload, event_key)
                        _mark_leg(envelope, "inbox")
            except EventsAdmissionRequired:
                raise
            except Exception:
                logger.warning("matrix_inbox_failed", extra={"makerspace_id": makerspace.pk})
        # Source adapters emit personal envelopes in their domain transaction.
        # This compatibility fan-out owns only the deliberately retained room/mail legs.
        payer_receipt = (feature == NotificationFeature.PAYMENTS and event == "payment_received"
                         and receipt_email_default(makerspace))
        mandatory_hardware = feature == "hardware_requests" and event in {"return_reminder", "closed_with_issue"}
        if enabled[NotificationChannel.EMAIL] or payer_receipt or mandatory_hardware:
            from apps.accounts.models import User
            from apps.integrations.staff_notifications import staff_user_ids_for_feature
            ids = staff_user_ids_for_feature(makerspace, feature, event, payload.scope)
            staff_ids = {email.strip().casefold(): pk for pk, email in User.objects.filter(
                pk__in=ids,
            ).values_list("pk", "email") if email}
            for delivery in payload.emails:
                check_cloud_fanout()
                if not (enabled[NotificationChannel.EMAIL] or mandatory_hardware
                        or (payer_receipt and delivery.audience == "requester")):
                    continue
                _dispatch_email_delivery(makerspace, feature, event, delivery, sync, delivered, failed, staff_ids,
                                         envelope=envelope)
        chat_text = payload.chat_text
        if chat_text is None:
            chat_text = render_chat_text(makerspace, feature, event, payload.text, payload.context)
        for channel in (
            NotificationChannel.TELEGRAM,
            NotificationChannel.SLACK,
            NotificationChannel.MATTERMOST,
            NotificationChannel.DISCORD,
            NotificationChannel.WEBHOOK,
            NotificationChannel.NATIVE_PUSH,
        ):
            check_cloud_fanout()
            if not enabled[channel] or not payload.staff_channels_enabled:
                continue
            try:
                with transaction.atomic():
                    if not _lock_leg(envelope, makerspace, f"room:{channel}"):
                        continue
                    logs = dispatch_channel(
                        makerspace=makerspace,
                        channel=channel,
                        feature=feature,
                        event=event,
                        payload=({**data, "event_key": str(event_key)}
                                 if channel == NotificationChannel.NATIVE_PUSH else data),
                        text_body=(
                            # Staff device push retains the adapter's staff wording rather
                            # than inheriting the editable room template.
                            payload.text
                            if channel == NotificationChannel.NATIVE_PUSH
                            else chat_text
                        ),
                        sync=sync,
                        scope=payload.scope,
                    )
                    _mark_leg(envelope, f"room:{channel}")
            except EventsAdmissionRequired:
                raise
            except Exception:
                check_cloud_fanout()
                _increment(failed, channel)
                logger.warning(
                    "lifecycle_channel_dispatch_failed",
                    extra={
                        "makerspace_id": getattr(makerspace, "pk", None),
                        "channel": channel,
                    },
                )
                continue
            for log in logs:
                if log.status == NotificationDeliveryStatus.SKIPPED:
                    # Neither delivered nor failed -- the same reasoning as the email skip
                    # above: the makerspace uninstalled this channel's module, and counting
                    # a skip as a delivery makes `bool(delivered_counts)` claim a reminder
                    # went out when nothing was sent.
                    continue
                target = (
                    failed
                    if log.status == NotificationDeliveryStatus.FAILED
                    else delivered
                )
                # Counted per room, so three rooms is three deliveries: the counts back
                # `bool(delivered_counts)`, and a partial fan-out must show both sides.
                _increment(target, channel)
    except (BudgetExpired, GuardLost, UnsupportedFanout, EventsAdmissionRequired):
        raise
    except Exception:
        from .notification_cloud_fanout import free
        if free():
            raise GuardLost("legacy_fanout_requires_reconciliation") from None
        logger.warning(
            "lifecycle_notification_failed",
            extra={
                "makerspace_id": getattr(makerspace, "pk", None),
                "feature": feature,
                "event": event,
            },
        )
    return NotificationResult(False, delivered, failed)


def notify_lifecycle(makerspace, *, feature, event, build, sync=False, snapshot_on_schedule=False,
                     dispatch_admitted=None):
    """Fan one lifecycle payload out according to the makerspace channel matrix."""
    if feature not in NotificationFeature.values or event not in FEATURE_EVENTS.get(feature, ()):
        logger.warning(
            "unknown_lifecycle_notification",
            extra={"feature": feature, "event": event},
        )
        return NotificationResult(False, {}, {})
    # Snapshot at the event, before on_commit/queue delays; all rooms and retries agree.
    from .fanout_jobs import stable_event_key
    occurred_at = timezone.now().isoformat()
    event_key = stable_event_key(makerspace.pk)
    try:
        from .notification_legacy import persist, dispatch, snapshot
        envelope = persist(makerspace, feature, event, None, event_key, occurred_at,
                           serialize=sync or snapshot_on_schedule)  # both store the body in this transaction
        if envelope.processed_at is not None:
            return NotificationResult(True, {}, {})
        occurred_at = envelope.context.get("occurred_at", occurred_at)
        if snapshot_on_schedule:
            payload = snapshot(envelope, build(), freeze_chat=True)

            def build():
                return payload
        if sync and not snapshot_on_schedule:
            return dispatch(envelope, build, True, occurred_at, event_key)
        def send():
            return dispatch(envelope, build, sync, occurred_at, event_key, snapshotted=snapshot_on_schedule)

        on_commit_admitted(send, dispatch_admitted)
    except EventsAdmissionRequired:
        raise
    except Exception:
        if snapshot_on_schedule:
            raise
        logger.warning(
            "lifecycle_notification_schedule_failed",
            extra={
                "makerspace_id": getattr(makerspace, "pk", None),
                "feature": feature,
                "event": event,
            },
        )
        return NotificationResult(False, {}, {})
    return NotificationResult(True, {}, {})
