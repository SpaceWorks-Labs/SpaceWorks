"""Round 12 shard 02 (decisions 832, 898): notification retention, inbox snooze and the membership segment - stored-instant ``liveness`` rows.

Same probe clocks and tenant-per-check discipline as shard 01. The retention windows are ELAPSED day counts (``timedelta(days=N)``, never a calendar
month), so a DST change inside the window moves nothing:

* ``retention.sweep_tenant_retention`` / ``run_notification_retention``  a READ inbox row is deleted when ``read_at < now - 90 d`` (strict); a ``sent``
  e-mail / delivery row when ``sent_at < now - 90 d``, a ``failed`` one when ``updated_at < now - 365 d`` and a ``skipped`` one when
  ``updated_at < now - 90 d`` (all strict: the row stays AT the cutoff)
* ``views_inbox_snooze.visible``  a snoozed inbox row reappears at ``snoozed_until <= now`` (inclusive)
* ``broadcasts.segment_members``  the ``active`` segment holds a member while ``term.ends_at > now`` and ``starts_at <= now``; the ``lapsed`` segment holds
  one once ``ends_at <= now`` (inclusive)
"""
from datetime import timedelta

from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO, effect, term_of_new_member
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)
_INBOX = make("apps.notifications.models_inbox.NotificationInboxRow", "read_at")
_MAIL_SENT = make("apps.integrations.models.EmailLog", "sent_at", status="sent")
_MAIL_FAILED = make("apps.integrations.models.EmailLog", "updated_at", status="failed")
_MAIL_SKIPPED = make("apps.integrations.models.EmailLog", "updated_at", status="skipped")
_LOG_SENT = make("apps.integrations.models.NotificationDeliveryLog", "sent_at", status="sent")
_LOG_FAILED = make("apps.integrations.models.NotificationDeliveryLog", "updated_at", status="failed")
_LOG_SKIPPED = make("apps.integrations.models.NotificationDeliveryLog", "updated_at", status="skipped")
_RETENTION = ((_INBOX, "due_lt", 90 * DAY), (_MAIL_SENT, "due_lt", 90 * DAY), (_MAIL_FAILED, "due_lt", 365 * DAY),
              (_MAIL_SKIPPED, "due_lt", 90 * DAY), (_LOG_SENT, "due_lt", 90 * DAY), (_LOG_FAILED, "due_lt", 365 * DAY),
              (_LOG_SKIPPED, "due_lt", 90 * DAY))
_SNOOZED = make("apps.notifications.models_inbox.NotificationInboxRow", "snoozed_until")


def _tenant_sweep(invoke, tenant, at, row):
    invoke(tenant.space, now=at, limit=100)


def _all_sweep(invoke, tenant, at, row):
    invoke(now=at, limit=100)


def _visible(invoke, tenant, at, row):
    from apps.notifications.models_inbox import NotificationInboxRow
    return invoke(NotificationInboxRow.objects.filter(makerspace=tenant.space), tenant.space, at)


def _segment(status):
    def call(invoke, tenant, at, row):
        return invoke(tenant.space, {"status": status})
    return call


def _term(ends):
    return lambda tenant, value: term_of_new_member(tenant, value, ends=ends)


def _member_of(row):
    return row.membership_id


def _segments(operation):
    ends, begins = _term(True), _term(False)
    adapters = [liveness(operation, ((ends, "live_gt", ZERO),), _segment("active"), expect=_member_of),
                liveness(operation, ((begins, "due_lte", ZERO),), _segment("active"), expect=_member_of),
                liveness(operation, ((ends, "due_lte", ZERO),), _segment("lapsed"), expect=_member_of)]

    def run(scenario, patch):
        for adapter in adapters:
            adapter(scenario, patch)
    return run


_R, _V, _B = "notifications.retention", "notifications.views_inbox_snooze", "notifications.broadcasts"
CASES = {
    key(_R, "sweep_tenant_retention"): liveness(key(_R, "sweep_tenant_retention"), _RETENTION, effect(_tenant_sweep, None),
                                                scoped=False, per_probe=True),
    key(_R, "run_notification_retention"): liveness(key(_R, "run_notification_retention"), _RETENTION,
                                                    effect(_all_sweep, None), scoped=False, per_probe=True),
    key(_V, "visible"): liveness(key(_V, "visible"), ((_SNOOZED, "due_lte", ZERO),), _visible),
    key(_B, "segment_members"): _segments(key(_B, "segment_members")),
}
DATABASE_CASES = set(CASES)
