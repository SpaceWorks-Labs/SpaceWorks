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
"""
from .reminder_kinds import ROUTED_EVENT_SOURCES, kind_for

DEFAULT_ORDER = ("whatsapp", "sms", "telegram", "slack", "mattermost", "discord")
DEAD = ("failed", "skipped")


def is_single_route(envelope):
    return envelope.source_kind in ROUTED_EVENT_SOURCES and kind_for(envelope) is not None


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
    return legs.exists() and not legs.exclude(state__in=DEAD).exists()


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
