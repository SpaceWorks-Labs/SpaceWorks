"""F1 owns delayed email/chat claims; uncertain deliveries are never auto-reclaimed."""

from datetime import timedelta

from django.utils.translation import gettext
from django.db import transaction

from apps.integrations.reminder_routing import lock_notification_makerspaces
from apps.accounts import rbac
from apps.core.lock_order import enter_pii_fence
from apps.integrations.models import EmailLog, NotificationDeliveryLog
from apps.integrations.delivery_lease import LeaseLost, lease_save
from apps.integrations.delivery_content import content, recipient_address
from apps.integrations.notify import NotificationResult
from apps.integrations.timing_dispatch import RELEASING
from apps.makerspaces.capability_eligibility import feature_enabled_servable_ids
from apps.operations.reminder_types import ReminderMessage, ReminderSource


def _logs(space, model):
    return rbac.scope_notification_policy(model.objects.all(), makerspace_id=space.pk)


# A held message this far past its release time speaks about something that is over.
STALE_AFTER = timedelta(days=7)


def discover(space, now, limit, tz):
    # Dispatch schedules the exact durable identity, with no subject content in F1.
    return ()


def build(space, row, now, tz):
    return ReminderMessage(title=gettext('Deferred delivery'), event=row.kind)


def _allowed(log, space):
    if (isinstance(log, EmailLog) and log.stream == 'notifications' and log.event == 'daily_digest'
            and not feature_enabled_servable_ids([log.makerspace_id], 'notifications.digests')):
        return False
    if (isinstance(log, EmailLog) and log.source_kind == 'event_invitation'
            and log.stream == 'events' and log.event == 'invitation'):
        # Explicit invitations use the same policy as immediate mail. _deliver
        # rechecks the live invitation/sender, modules, suppression and opt-outs;
        # the automatic-notification matrix must not discard a quiet-hours invite.
        return True
    from apps.integrations.email_preferences import blocked_reason
    from apps.integrations.dispatch_policy import email_module_blocks
    from apps.integrations.notification_catalog import is_notification_enabled, receipt_email_default
    from apps.integrations.recipients import feature_available
    from apps.notifications.preferences import STREAM_FEATURES
    family = log.feature or STREAM_FEATURES.get(getattr(log, 'stream', ''), getattr(log, 'stream', ''))
    if family and not feature_available(space, family):
        return False
    if isinstance(log, EmailLog):
        from apps.notifications.inbox import eligible_owner
        if log.recipient_id and not eligible_owner(space, log.recipient_id):
            return False
        return not (blocked_reason(space, recipient_address(log), user_id=log.recipient_id,
                                  feature=log.feature, stream=log.stream, event=log.event)
                    or email_module_blocks(space, log.stream, log.event)) and (
            not family or is_notification_enabled(space, family, 'email') or
            (family == 'payments' and log.event == 'payment_received' and receipt_email_default(space)))
    return is_notification_enabled(space, log.feature, log.channel)


def dispatch(space, row, message, now, tz):
    from apps.integrations.quiet_hours import quiet_until
    from apps.integrations.timing_dispatch import defer_log
    if row.kind.startswith('digest'):
        return _digest(space, row, now)
    kind, log_id, _due = row.subject.split(':', 2)
    model = EmailLog if kind == 'email' else NotificationDeliveryLog
    log = _logs(space, model).filter(pk=int(log_id), status='pending', error=f'deferred:{kind}:{_due}').first()
    if log is None:
        return NotificationResult(False)
    stale = now >= row.due_at + STALE_AFTER
    if not stale and quiet_until(space, 'email' if kind == 'email' else log.channel, now):
        try:
            defer_log(log, kind=kind, now=now)
        except LeaseLost:
            return NotificationResult(False)
        return NotificationResult(True)
    from .delivery_sources import finished, prepare
    # Sources resolve live recipients as well as content. Suppression must use
    # that address, rather than the account address captured before quiet hours.
    if stale or (isinstance(log, EmailLog) and not prepare(log)) or not _allowed(log, space):
        log.status, log.error = 'skipped', 'expired_before_release' if stale else 'notification_disabled_before_release'
        try:
            lease_save(log, ['status', 'error', 'updated_at'])
        except LeaseLost:
            return NotificationResult(False)
        finished(log)
        return NotificationResult(False)
    token = RELEASING.set(True)
    try:
        # The F1 claim is already committed. Re-use delivery-time suppression/module checks.
        if kind == 'email':
            from apps.integrations.dispatch import _deliver
            _deliver(log)
            channel = 'email'
        else:
            from apps.integrations.dispatch_channels import _deliver_notification
            _deliver_notification(log)
            channel = log.channel
        return NotificationResult(False, {channel: 1} if log.status == 'sent' else {},
                                  {channel: 1} if log.status == 'failed' else {})
    finally:
        RELEASING.reset(token)


def _digest(space, row, now):
    from apps.integrations.dispatch import dispatch_email
    from apps.integrations.dispatch_policy import never_deferred
    from apps.integrations.quiet_hours import quiet_until
    from apps.integrations.timing_dispatch import defer_log
    _, user_id, due = row.subject.split(':', 2)
    queryset = _logs(space, EmailLog).filter(
        recipient_id=int(user_id), status='pending', error=f'deferred:digest:{due}',
    ).order_by('pk')
    digests_enabled = space.pk in feature_enabled_servable_ids([space.pk], 'notifications.digests')
    stale = now >= row.due_at + STALE_AFTER
    quiet = not stale and quiet_until(space, 'email', now)
    # A disabled digest must not be converted to ordinary quiet-hours email.
    if digests_enabled and quiet:
        for log in queryset.iterator():
            try:
                defer_log(log, kind='email', now=now)
            except LeaseLost:
                continue
        return NotificationResult(True)
    groups = {}
    ordinary = []
    # Bound each batch. Tail gets its own reminder identity rather than disappearing.
    with transaction.atomic():
        enter_pii_fence((space.pk,))
        lock_notification_makerspaces((space.pk,), role="write", serialize=True)
        for log in queryset.select_for_update()[:200]:
            from .delivery_sources import digestible, prepare
            if not stale and (not digestible(log) or never_deferred(log.stream, log.event)):
                ordinary.append(log)
                continue
            allowed = not stale and digests_enabled and prepare(log) and _allowed(log, space)
            if allowed:
                # Preserve family and address boundaries so a queued summary can
                # still honour opt-outs and matrix changes at SMTP delivery time.
                from apps.notifications.preferences import STREAM_FEATURES
                family = log.feature or STREAM_FEATURES.get(log.stream, log.stream)
                groups.setdefault((family, recipient_address(log), log.audience), []).append(log)
            log.status = 'skipped'
            log.error = ('included_in_daily_digest' if allowed else
                         'expired_before_release' if stale else 'notification_disabled_before_release')
            try:
                lease_save(log, ['status', 'error', 'updated_at'])
            except LeaseLost:
                if allowed:
                    groups[(family, recipient_address(log), log.audience)].remove(log)
                continue
        token = RELEASING.set(True)
        summaries = []
        try:
            for (family, address, audience), mails in groups.items():
                summaries.append(dispatch_email(
                    makerspace=space, to_email=address, recipient_id=int(user_id), feature=family,
                    subject=gettext('{name}: daily notification digest').format(name=space.name),
                    text_body='\n\n'.join(f'{content(mail).subject}\n{content(mail).text_body}' for mail in mails),
                    stream='notifications', event='daily_digest', audience=audience, sync=False,
                    source_kind='notification_digest',
                    source_metadata={'entries': [mail.pk for mail in mails]},
                ))
        finally:
            RELEASING.reset(token)
    # Ordinary delivery may enter its own campaign or envelope locks and provider I/O.
    for log in ordinary:
        try:
            if quiet and defer_log(log, kind='email', now=now):
                continue
        except LeaseLost:
            continue
        token = RELEASING.set(True)
        try:
            from .dispatch_delivery import _deliver
            _deliver(log)
        finally:
            RELEASING.reset(token)
    with transaction.atomic():
        lock_notification_makerspaces((space.pk,), role="write")
        # A full batch may leave a tail; F1 identities are immutable after claims.
        remaining = list(queryset[:200])
        if remaining:
            from apps.operations.reminder_services import schedule_reminders
            schedule_reminders(makerspace=space, source='notifications.deferred',
                               subject=f'digest:{user_id}:{due}', kind=f'digest-tail-{remaining[0].pk}',
                               due_at=row.due_at if stale else now)
        queued = sum(summary.status not in {'failed', 'skipped'} for summary in summaries)
        failed = sum(summary.status == 'failed' for summary in summaries)
        return NotificationResult(False, {'email': queued} if queued else {},
                                  {'email': failed} if failed else {})


# Decision 254: not `request_workflow` -- that module answers off while the Inventory switch is off, which would
# strand every deferred (quiet-hours, digest) email in a space that does not lend.
DEFERRED_SOURCE = ReminderSource('notifications.deferred', 'staff_admin', discover, build,
                                 dispatch=dispatch, requires_notifications=False,
                                 hands_over_in_claim=False, failure_is_final=True)
