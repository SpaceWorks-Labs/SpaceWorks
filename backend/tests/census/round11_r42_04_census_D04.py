"""Round 42 shard 04: limits written as ``now - span`` on a passed-in instant - the once-a-day claims, the reminder
lease, unbound refunds, a stuck announcement and the retry windows of mail and room messages.
"""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_r40a_00_census_D04 import Rows, STEPS, case_of, matches, row, table

LAPSED = (True, True, False)  # the limit instant itself counts


class _Markers(Rows):
    def get_or_create(self, name, defaults):
        if not self.filter(name=name).rows:
            self.rows.append(row(len(self.rows) + 1, name=name, **defaults))


def _day_claim(invoke, case, patch, module):
    for step, claimed in zip(STEPS, LAPSED):
        marker = row(1, name=module.MARKER, last_run_at=case.now - timedelta(hours=24) + step)
        table(patch, module.PeriodicTaskRun, marker, kind=_Markers)
        assert invoke(case.now) is claimed, (case.name, step)
        assert (marker.last_run_at == case.now) is claimed, (case.name, step)
    table(patch, module.PeriodicTaskRun, kind=_Markers)
    assert invoke(case.now) is True, case.name  # the first run of all claims at once


def alert_day(invoke, case, patch):
    from apps.operations import operator_alerts as module
    _day_claim(invoke, case, patch, module)


def digest_day(invoke, case, patch):
    from apps.operations import problem_digest as module
    _day_claim(invoke, case, patch, module)


def lease(invoke, case, patch):
    from apps.operations import reminder_handover as module
    from apps.operations.models_reminders import ReminderSchedule
    state = ReminderSchedule.State
    rows = Rows(*[row(i, source="s", state=state.CLAIMED, claim_token="t",
                      claimed_at=case.now - timedelta(hours=1) + step) for i, step in enumerate(STEPS)])
    patch.setattr(module, "_reminder_write", lambda pk: nullcontext())
    patch.setattr(module, "_reminders", lambda space: rows)
    invoke(case.space(), NS(key="s"), case.now)
    assert [item.state == state.PENDING for item in rows.rows] == list(LAPSED), case.name


def unbound_refunds(invoke, case, patch):
    from apps.payments import gateway_poll as module
    space = case.space()
    refund = lambda pk, made, external=None: row(pk, payment=NS(makerspace=space), status=module.Refund.Status.PENDING,
                                                 provider="stripe", external_refund_id=external, created_at=made)
    patch.setattr(module, "_poll_batch", lambda rows, key: rows)
    table(patch, module.Refund, *[refund(i, case.now - timedelta(minutes=5) + step) for i, step in enumerate(STEPS)],
          refund(3, case.now, "re_1"))
    assert [item.pk for item in invoke(space, case.now)] == [0, 1, 3], case.name  # a bound one is asked at once


def stuck(invoke, case, patch):
    from apps.space_controls import announcement_claims as module
    announcement = NS()
    for step, late in zip(STEPS, LAPSED):
        table(patch, module.Claim, row(1, announcement=announcement, sent_at=None,
                                       claimed_at=case.now - timedelta(hours=1) + step))
        assert invoke(announcement, case.now) is late, (case.name, step)


def retried_mail(invoke, case, patch):
    from apps.integrations.mail_providers import budget_config
    from apps.integrations.models import EmailLog
    patch.setattr(budget_config, "free_profile", lambda: False)
    wanted = invoke(case.now)
    for step, waits in zip(STEPS, (False, True, True)):  # the automatic retry reaches twenty minutes back
        item = row(1, status=EmailLog.Status.FAILED, error="", email_retry_at=None, attempts=0,
                   updated_at=case.now - timedelta(minutes=20) + step)
        assert matches(item, wanted) is waits, (case.name, step)


def room_messages(invoke, case, patch):
    from apps.integrations.mail_providers import budget_config
    from apps.integrations.models import NotificationDeliveryLog
    patch.setattr(budget_config, "free_profile", lambda: False)
    message = lambda pk, at: row(pk, status="failed", error="notification_delivery_failed", attempts=1,
                                 makerspace_id=8, updated_at=at, lease_token=None)
    table(patch, NotificationDeliveryLog,
          *[message(i, case.now - timedelta(minutes=20) + step) for i, step in enumerate(STEPS)])
    assert invoke(NS(pk=8), case.now) == 2, case.name
    assert [item.status for item in NotificationDeliveryLog.objects] == ["failed", "skipped", "skipped"], case.name


CASES = dict((
    case_of("operations.operator_alerts", "_claim", alert_day),
    case_of("operations.problem_digest", "_claim", digest_day),
    case_of("operations.reminder_handover", "take_over", lease),
    case_of("payments.gateway_poll", "_pending_refunds", unbound_refunds),
    case_of("space_controls.announcement_claims", "has_stuck", stuck),
    case_of("space_controls.held_mail", "_retry_waits", retried_mail),
    case_of("space_controls.held_notices", "_room_messages", room_messages),
))
