"""The three reminder nudges added by FEAT-MESSAGING: grace ending, payment pending, application waiting.

Each is an ordinary `operations` ReminderSource (discover -> claim -> build -> dispatch, fenced and
idempotent by `ReminderSchedule`) whose dispatch reserves ONE personal envelope through the shared
`fanout`, carrying a catalogue event the member already controls (see `reminder_kinds`). Nothing
here changes the services that own terms, payments or applications: they are only READ, and the
nudge is re-validated against live state at discovery, build, dispatch and send.
"""
from datetime import timedelta

from django.utils import timezone
from django.utils.translation import gettext

from apps.integrations.notification_sources import NotificationSource, register_source
from apps.operations.reminder_types import ReminderMessage, ReminderSource, ReminderSubject
from .reminder_kinds import APPLICATION_SOURCE, BY_KEY, GRACE_ENDING_SOURCE, PAYMENT_SOURCE

DAY = timedelta(days=1)
LOOKBACK = timedelta(days=60)
MEMBERSHIP_PAYMENT_SUBJECTS = ("membership_term", "makerspace_membership", "membership_term_start")
SETTINGS_DEFAULTS = {"grace_ending_enabled": True, "payment_pending_after_hours": 48, "application_waiting_after_days": 3}


def setting(space, name):
    from .models_reminder_routing import ReminderRoutingSettings
    row = ReminderRoutingSettings.objects.filter(makerspace_id=space.pk).first()
    return getattr(row, name) if row else SETTINGS_DEFAULTS[name]


def _scoped(model, space, **filters):
    from apps.accounts import rbac
    return rbac.scope_for_scheduled_work(model.objects.all(), makerspace_id=space.pk).filter(**filters)


def _lifecycle_mail(space):
    from apps.makerspaces.platform import feature_enabled
    return feature_enabled(space, "membership.lifecycle_mail")


def _owner_live(user):
    return bool(user and user.is_active and user.access_status == "active" and not user.is_tenant_dump_stub
                and not user.deletion_requested_at)


# ---- grace ending -------------------------------------------------------------------------

def _grace_terms(space):
    from apps.makerspaces.membership_renewal_reminders import _terms
    return _terms(space)


def _grace_window(term):
    from apps.makerspaces.membership_renewals import grace_end
    end = grace_end(term)
    return (end - DAY, end) if end - term.ends_at > DAY else None


def _grace_key(space, term):
    from apps.makerspaces.membership_renewal_reminders import _key
    return _key(space, term, "grace_ending")


def _outranked(space, source, pk, now):
    """The renewal mail wins over the grace nudge, a due-payment mail over the pending one (one per item and pass)."""
    from apps.operations.reminder_handover import handed_lately
    return handed_lately(space, source, pk, now)


def _grace_term(space, subject):
    from apps.makerspaces.membership_renewal_reminders import _term_pk
    pk = _term_pk(subject)
    return _grace_terms(space).filter(pk=pk).first() if pk else None


def _grace_covers(space, term, subject, due_at, start):
    """This last day's nudge: by key, or a row from before the date was in the key."""
    return subject == _grace_key(space, term) if ":" in subject else due_at >= start


def _grace_current(space, reminder, now):
    if not (_lifecycle_mail(space) and setting(space, "grace_ending_enabled")):
        return None
    term = _grace_term(space, reminder.subject)
    window = _grace_window(term) if term else None
    if window is None or not window[0] <= now < window[1] or _outranked(space, "membership.renewal", term.pk, now):
        return None
    if ":" in reminder.subject:
        if reminder.subject != _grace_key(space, term):
            return None
    elif reminder.due_at != window[0]:
        return None
    return term if _owner_live(term.membership.user) else None


def discover_grace(space, now, limit, local_tz):
    if not (_lifecycle_mail(space) and setting(space, "grace_ending_enabled")):
        return
    from django.db.models import Q
    from apps.operations.models_reminders import ReminderSchedule
    terms = _grace_terms(space).filter(ends_at__lte=now, ends_at__gte=now - LOOKBACK)
    taken = 0
    for term in terms.order_by("ends_at", "pk").iterator(chunk_size=100):
        if taken >= limit:
            break
        window = _grace_window(term)
        if not window or not window[0] <= now < window[1]:
            continue
        rows = _scoped(ReminderSchedule, space, source="membership.grace_ending", kind="grace_ending").filter(
            Q(subject=str(term.pk)) | Q(subject=_grace_key(space, term))).values_list("subject", "due_at")
        if any(_grace_covers(space, term, subject, due_at, window[0]) for subject, due_at in rows):
            continue
        if _outranked(space, "membership.renewal", term.pk, now):
            continue
        taken += 1
        yield ReminderSubject(_grace_key(space, term), "grace_ending", window[0])


def build_grace(space, reminder, now, local_tz):
    if _grace_current(space, reminder, now) is None:
        # More grace since it was claimed: the nudge waits for the new last day.
        term = _grace_term(space, reminder.subject)
        window = _grace_window(term) if term else None
        if window and now < window[0]:
            from apps.operations.reminder_services import release_claim
            release_claim(makerspace=space, reminder=reminder, retry_at=window[0])
        return None
    return ReminderMessage(title=gettext("Membership grace period ending"), event="grace_started")


def _unscheduled(queryset, space, source, kind):
    """REVIEW-960 F4: drop subjects that already have a schedule row BEFORE the per-sweep limit, so the
    oldest `limit` already-reminded rows can never shadow newer ones (same rule as payments/reminders.py)."""
    from django.db.models import CharField, Exists, OuterRef
    from django.db.models.functions import Cast
    from apps.operations.models_reminders import ReminderSchedule
    existing = _scoped(ReminderSchedule, space, source=source, kind=kind, subject=Cast(OuterRef("pk"), CharField()))
    return queryset.annotate(_has_schedule=Exists(existing)).filter(_has_schedule=False)


# ---- payment pending ----------------------------------------------------------------------

def _payments(space):
    from apps.payments.models import Payment
    return _scoped(Payment, space, status="pending", subject_type__in=MEMBERSHIP_PAYMENT_SUBJECTS,
                   member__isnull=False)


def discover_payments(space, now, limit, local_tz):
    hours = setting(space, "payment_pending_after_hours")
    if not hours or not _lifecycle_mail(space):
        return
    after = timedelta(hours=hours)
    rows = _payments(space).filter(created_at__lte=now - after, created_at__gte=now - LOOKBACK)
    from apps.operations.reminder_handover import without_handed_lately
    rows = without_handed_lately(rows, space, "payments.due", now)  # before the limit: they never fill a batch
    for payment in _unscheduled(rows, space, "membership.payment_pending", "payment_pending").order_by(
            "created_at", "pk")[:limit]:
        yield ReminderSubject(str(payment.pk), "payment_pending", payment.created_at + after)


def _payment_current(space, reminder, now):
    hours = setting(space, "payment_pending_after_hours")
    if not (hours and _lifecycle_mail(space) and reminder.subject.isdecimal()):
        return None
    payment = _payments(space).select_related("member").filter(pk=int(reminder.subject)).first()
    if payment is None or payment.created_at + timedelta(hours=hours) != reminder.due_at or now < reminder.due_at:
        return None
    if _outranked(space, "payments.due", payment.pk, now):
        return None
    return payment if _owner_live(payment.member) else None


def build_payment(space, reminder, now, local_tz):
    if _payment_current(space, reminder, now) is None:
        return None
    return ReminderMessage(title=gettext("Membership payment pending"), event="payment_due")


# ---- application waiting ------------------------------------------------------------------

def _applications(space):
    from apps.makerspaces.models import MembershipRequest
    return _scoped(MembershipRequest, space, kind="request", state__in=("requested", "awaiting_vouches"),
                   user__isnull=False)


def discover_applications(space, now, limit, local_tz):
    days = setting(space, "application_waiting_after_days")
    if not days or not _lifecycle_mail(space):
        return
    after = timedelta(days=days)
    rows = _applications(space).filter(created_at__lte=now - after, created_at__gte=now - 3 * LOOKBACK)
    for row in _unscheduled(rows, space, "membership.application_waiting", "waiting").order_by(
            "created_at", "pk")[:limit]:
        yield ReminderSubject(str(row.pk), "waiting", row.created_at + after)


def _application_current(space, reminder, now):
    days = setting(space, "application_waiting_after_days")
    if not (days and _lifecycle_mail(space) and reminder.subject.isdecimal()):
        return None
    row = _applications(space).select_related("user").filter(pk=int(reminder.subject)).first()
    if row is None or row.created_at + timedelta(days=days) != reminder.due_at or now < reminder.due_at:
        return None
    if row.expires_at and row.expires_at <= now:
        return None
    return row if _owner_live(row.user) else None


def build_application(space, reminder, now, local_tz):
    if _application_current(space, reminder, now) is None:
        return None
    return ReminderMessage(title=gettext("Membership application waiting"), event="request_pending")


# ---- shared dispatch / source -------------------------------------------------------------

def _revision(row_pk, anchor, reminder):
    from apps.operations.notifications_p2 import revision
    return revision(row_pk, anchor, reminder.pk)


def _emit(space, reminder, now, result_row, owner, kind, source_kind, anchor):
    from apps.operations.notifications_p2 import fanout, finish_reminder
    spec = BY_KEY[kind]
    result = fanout(row=result_row, space=space, feature="members", stream="membership", event=spec.event,
        source_kind=source_kind, revision=_revision(result_row.pk, anchor, reminder), owner=owner,
        owner_body=lambda: _default_body(space, owner, kind, source_kind, spec.event, result_row.pk), staff=False, rooms=False,
        context={"reminder_id": reminder.pk})
    finish_reminder(space, reminder, now, result)
    return result


def _default_body(space, owner, kind, source_kind, event, source_id):
    from .reminder_wording import compose, subject_values
    values = subject_values(space, owner, source_kind, event, source_id)
    subject, body, _ = compose(space.pk, kind, values, use_defaults=True)
    return {"subject": subject, "text": body, "html": "", "link": values["link"]}


def dispatch_grace(space, reminder, message, now, local_tz):
    term = _grace_current(space, reminder, now)
    if term:
        return _emit(space, reminder, now, term, term.membership.user, "grace_ending", GRACE_ENDING_SOURCE, term.ends_at)


def dispatch_payment(space, reminder, message, now, local_tz):
    payment = _payment_current(space, reminder, now)
    if payment:
        return _emit(space, reminder, now, payment, payment.member, "payment_pending", PAYMENT_SOURCE, payment.created_at)


def dispatch_application(space, reminder, message, now, local_tz):
    row = _application_current(space, reminder, now)
    if row:
        return _emit(space, reminder, now, row, row.user, "application_waiting", APPLICATION_SOURCE, row.created_at)


def _reminder_for(envelope):
    from apps.operations.models_reminders import ReminderSchedule
    reminder_id = envelope.context.get("reminder_id")
    return ReminderSchedule.objects.filter(pk=reminder_id, makerspace_id=envelope.makerspace_id).first() if reminder_id else None


def _eligible_with(current, anchor_of, owner_of):
    def eligible(envelope):
        reminder = _reminder_for(envelope)
        space = envelope.makerspace
        row = current(space, reminder, timezone.now()) if reminder else None
        return bool(row is not None and owner_of(row).pk == envelope.recipient_id
                    and envelope.source_id == str(row.pk)
                    and envelope.revision == _revision(row.pk, anchor_of(row), reminder))
    return eligible


def _render(envelope):
    from .reminder_kinds import kind_for
    return _default_body(envelope.makerspace, envelope.recipient, kind_for(envelope),
                         envelope.source_kind, envelope.event, envelope.source_id)


def register():
    register_source(GRACE_ENDING_SOURCE, NotificationSource(
        _eligible_with(_grace_current, lambda term: term.ends_at, lambda term: term.membership.user), _render))
    register_source(PAYMENT_SOURCE, NotificationSource(
        _eligible_with(_payment_current, lambda p: p.created_at, lambda p: p.member), _render))
    register_source(APPLICATION_SOURCE, NotificationSource(
        _eligible_with(_application_current, lambda row: row.created_at, lambda row: row.user), _render))


def reminder_sources():
    gate = {"module": "membership", "feature": "membership.lifecycle_mail"}
    return (
        ReminderSource(key="membership.grace_ending", discover=discover_grace, build=build_grace,
                       dispatch=dispatch_grace, waits_for_quiet_hours=True, **gate),
        ReminderSource(key="membership.payment_pending", discover=discover_payments, build=build_payment,
                       dispatch=dispatch_payment, waits_for_quiet_hours=True, **gate),
        ReminderSource(key="membership.application_waiting", discover=discover_applications,
                       build=build_application, dispatch=dispatch_application, **gate),
    )
