"""Exactly ONE message per reminder per member: preferred channel, then the space's fallback order, then email.

What the existing dispatch already guaranteed, and what it did not (verified 2026-11-19):

* `NotificationEnvelope.dedup_key` is unique, and every reminder source builds it from
  (space, source, subject row, revision, event, recipient) where the revision carries the term
  period and the `ReminderSchedule` row -- so a retried or doubly-run worker re-reserves the SAME
  envelope. `ReminderSchedule` is itself unique per (space, source, subject, kind, offset). That is
  the per-(member, kind, period) idempotence and it needs no new table.
* `notification_resolution.resolve` returned EVERY selected channel at once and only used email as
  a fallback after all others failed, so a member with SMS, Telegram and email enabled received
  three copies. That is what this module changes, for reminder envelopes only.

Mechanism: `choose` narrows the resolved targets to the inbox record plus at most one personal
channel. While any personal leg is live (queued, quiet-hours deferred, retrying, held on an
unknown outcome or accepted) the envelope stays on that channel; only when every opened leg ended
`failed` or `skipped` does the next channel open. `NotificationDelivery.single_route` plus the
partial unique index `uniq_single_route_live_leg` make that a database guarantee: two workers racing
to open different channels cannot both succeed. STOP, quiet hours and consent stay with the existing
per-delivery gates: quiet hours DEFER the leg (it stays live, so no other channel opens), and a STOP
or lost consent makes the leg `skipped`, which opens the next channel.
A verified WhatsApp delivery or read settles the reminder even if a fallback still holds the slot.
"""
from django.db.models import F
from apps.core.lock_order import lock_makerspaces as lock_notification_makerspaces

from .fanout_attempt import held_shell_id
from .models_contract import NotificationEnvelope
from .reminder_kinds import ROUTED_EVENT_SOURCES, kind_for

DEFAULT_ORDER = ("whatsapp", "sms", "telegram", "slack", "mattermost", "discord")
DEAD = ("failed", "skipped")
WHATSAPP_SETTLED = "whatsapp_settled"


def is_single_route(envelope):
    return envelope.source_kind in ROUTED_EVENT_SOURCES and kind_for(envelope) is not None


def whatsapp_settled(envelope):
    if envelope.routing_snapshot.get(WHATSAPP_SETTLED) is True:
        return True
    # Reminders settled before the envelope marker rely on their retained delivery fact.
    return envelope.deliveries.filter(makerspace_id=envelope.makerspace_id,
        channel="whatsapp", state__in=("delivered", "read")).exists()


def mark_whatsapp_settled(envelope):
    """Persist a positive fact while holding the envelope lock."""
    if envelope.routing_snapshot.get(WHATSAPP_SETTLED) is not True:
        envelope.routing_snapshot[WHATSAPP_SETTLED] = True
        envelope.save(update_fields=["routing_snapshot"])


def preserve_whatsapp_settlement(rows):
    """Keep settlement when deleting positive facts under their envelope and delivery locks."""
    positive = rows.filter(channel="whatsapp", state__in=("delivered", "read")).select_related("envelope")
    for row in positive.order_by("pk").iterator():
        envelope = row.envelope
        if row.makerspace_id == envelope.makerspace_id and (row.single_route or is_single_route(envelope)):
            mark_whatsapp_settled(envelope)


def supersede_unclaimed_fallback(row):
    """Skip an unclaimed fallback under its envelope and delivery locks."""
    if row.state != "retrying" or row.claim_until is not None or row.ambiguous_count:
        return False
    # A completed non-ambiguous refusal schedules backoff and releases its claim.
    if row.attempt_count and (not row.retryable or row.next_attempt_at is None):
        return False
    if row.channel == "email":
        from .notification_email_source import supersede_email_retry
        if not supersede_email_retry(row):
            return False
    elif row.provider_id:
        return False
    if row.channel == "native_push" and _push_may_have_sent(row):
        return False
    row.state, row.last_error, row.retryable = "skipped", "superseded_by_delivery", False
    row.next_attempt_at = None
    row.save(update_fields=["state", "last_error", "retryable", "next_attempt_at", "updated_at"])
    return True


def _push_may_have_sent(row):
    from django.apps import apps

    if not apps.is_installed("apps.notifications"):
        return row.attempt_count > 0
    children = apps.get_model("notifications", "MemberPushDelivery")
    return children.objects.filter(envelope_delivery=row, status__in=["sending", "held", "sent"]).exists()


def lock_delivery_envelopes(rows=None, *, envelopes=None, makerspace_ids=(), serialize_makerspace=False,
                            skip_locked=False, for_delete=False):
    """Lock notification parents under the repository order in apps.core.lock_order."""
    queryset = rows if rows is not None else envelopes
    using = queryset.db if queryset is not None else "default"
    lock_notification_makerspaces(makerspace_ids, role="write", using=using, serialize=serialize_makerspace)
    if rows is not None:
        parent_ids = rows.filter(envelope__makerspace_id=F("makerspace_id")).order_by().values("envelope_id")
        envelopes = NotificationEnvelope.objects.using(using).filter(pk__in=parent_ids)
    if envelopes is None:
        return []
    wanted, shell = None, held_shell_id()
    if shell is not None:
        # In one fan-out job: its older envelope first, in the same PK-ordered statement.
        wanted = set(envelopes.values_list("pk", flat=True))
        envelopes = NotificationEnvelope.objects.using(using).filter(pk__in=sorted(wanted | {shell}))
    locked = (envelopes.order_by("pk").select_for_update(no_key=not for_delete, skip_locked=skip_locked)
        .values_list("pk", flat=True))
    return [pk for pk in locked if wanted is None or pk in wanted]


def fallback_order(space_id):
    from .models_reminder_routing import ReminderRoutingSettings
    row = ReminderRoutingSettings.objects.filter(makerspace_id=space_id).first()
    return tuple(row.fallback_order) if row and row.fallback_order else DEFAULT_ORDER


def channel_order(envelope, channels):
    """The member's saved order first, then the space fallback order, then anything else, email last."""
    from .notification_personal_policy import preference_for
    saved = preference_for(envelope.makerspace, envelope.recipient, envelope.feature)
    order = [c for c in (saved.channels if saved else []) if c != "in_app"]
    order += [c for c in fallback_order(envelope.makerspace_id) if c != "email"]
    order += [c for c in channels if c not in ("in_app", "email")]
    order.append("email")
    return list(dict.fromkeys(order))


def choose(envelope, targets, channels):
    """Inbox targets plus at most one personal target (see module docstring)."""
    inbox = [t for t in targets if t.channel == "in_app"]
    if whatsapp_settled(envelope):
        return inbox
    personal = [t for t in targets if t.channel != "in_app"]
    legs = envelope.deliveries.exclude(channel="in_app")
    live = set(legs.exclude(state__in=DEAD).values_list("channel", flat=True))
    if live:
        return inbox + [t for t in personal if t.channel in live]
    tried = set(legs.values_list("channel", flat=True))
    order = channel_order(envelope, channels)
    rank = {channel: index for index, channel in enumerate(order)}
    pool = sorted((t for t in personal if t.channel not in tried), key=lambda t: rank.get(t.channel, len(rank)))
    return inbox + pool[:1]


def exhausted(envelope):
    """True when personal legs were opened and every one ended failed/skipped (a next channel may open)."""
    legs = envelope.deliveries.exclude(channel="in_app")
    return legs.exists() and not legs.exclude(state__in=DEAD).exists() and not whatsapp_settled(envelope)


RENEWAL_KINDS = frozenset({"renewal_due", "grace_started", "grace_ending", "lapsed"})


def eligible_memberships(makerspace, kind):
    """The active memberships a reminder of `kind` may target (FEAT-GROUPINGS smart-group seam).

    A renewal-family reminder must not be sent to a member their plan will not renew: when
    `membership.groupings` is on, a member on a plan with a `renewal_smart_group` is dropped unless they
    match that group (`renewal_group_eligible`'s rule, evaluated in one pass per plan through
    `smart_group_queryset`). Payment and application nudges are not group-scoped. The per-kind
    sources still apply their own live checks on top.
    """
    from apps.accounts import rbac
    from apps.makerspaces.models import MakerspaceMembership
    base = rbac.scope_for_scheduled_work(
        MakerspaceMembership.objects.filter(status="active"), makerspace_id=makerspace.pk)
    if kind not in RENEWAL_KINDS:
        return base
    from apps.makerspaces.membership_features import membership_feature_on
    if not membership_feature_on(makerspace, "groupings"):
        return base
    from django.db.models import OuterRef, Subquery
    from apps.groupings.smart import matches_ids
    from apps.makerspaces.models import MembershipPlan, MembershipTerm
    latest = MembershipTerm.objects.filter(membership=OuterRef("pk")).exclude(status="cancelled").order_by(
        "-ends_at", "-pk")
    on_plan = base.alias(_rm_plan=Subquery(latest.values("plan_id")[:1]))
    blocked = set()
    for plan in MembershipPlan.objects.filter(makerspace=makerspace, renewal_smart_group__isnull=False
                                              ).select_related("renewal_smart_group"):
        group = plan.renewal_smart_group
        passing = matches_ids(group, makerspace) if group.archived_at is None else set()
        blocked |= set(on_plan.filter(_rm_plan=plan.pk).values_list("pk", flat=True)) - passing
    return base.exclude(pk__in=blocked) if blocked else base
