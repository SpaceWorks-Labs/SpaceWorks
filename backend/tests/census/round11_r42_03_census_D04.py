"""Round 42 shard 03: limits written as ``now - span`` on a passed-in instant - wallet retries, staff reminders, kept
repair answers, missed guest offers, undecided payment claims, unseen staff notices.

Rows one microsecond before, at and after each limit are answered by the function's own query. The spans are written
here as numbers, so a changed number fails as well as a changed comparison.
"""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS

from django.db.models import Q

from tests.census.round11_r40a_00_census_D04 import Rows, STEPS, case_of, matches, row, table


def _backed_off(invoke, case):
    wanted = invoke(case.now)
    for step, waiting in zip(STEPS, (False, False, True)):  # a day after the failure the push is tried again
        item = row(1, voided_at=case.now, push_attempts=5, last_push_failed_at=case.now - timedelta(days=1) + step)
        assert matches(item, wanted) is waiting, (case.name, step)
        item.push_attempts = 4  # the quick attempts are not over
        assert matches(item, wanted) is False, case.name


def voids(invoke, case, patch):
    _backed_off(invoke, case)


def closed(invoke, case, patch):
    from apps.card_designs.wallet import push as module
    patch.setattr(module, "closed_space_q", lambda: Q(pk=1))
    _backed_off(invoke, case)


def recent_reminders(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.hardware_requests import manual_reminders as module
    from apps.hardware_requests.models import HardwareRequest
    space = case.space()
    entry = lambda pk, at: row(pk, makerspace=space, action=module.ACTION, actor=NS(), created_at=at,
                               target_type=HardwareRequest._meta.label_lower, target_id=str(pk), meta={"queued": True})
    table(patch, AuditLog, *[entry(i, case.now - timedelta(hours=24) + step) for i, step in enumerate(STEPS, 1)])
    assert invoke(space, [1, 2, 3], case.now) == [2, 3], case.name


def kept_answers(invoke, case, patch):
    from apps.integrations import broadcasts_worker
    from apps.maintenance.models import TechnicianDispatch
    from apps.maintenance.repairs import dispatch_sweep as module
    asked = []
    patch.setattr(broadcasts_worker, "recovery_rows", lambda rows, field, label: rows)
    patch.setattr(module, "cache", NS(get=lambda name: asked.append(name)))
    table(patch, TechnicianDispatch, *[row(i, status="sending", provider_message_id="",
                                           sent_at=case.now - timedelta(days=7) + step)
                                       for i, step in enumerate(STEPS)])
    invoke(case.now, {})
    assert asked == [module._ANSWER_KEY.format(2)], (case.name, asked)


def missed_offers(invoke, case, patch):
    from apps.makerspaces import guest_pass_sponsoring as module
    from apps.tenant_migration import space_history
    space = case.space()
    settled = []
    patch.setattr(space_history, "only_from_here", lambda rows, field: rows)
    patch.setattr(module, "settle_invite", lambda pk, now=None: settled.append(pk))
    offer = lambda pk, made, withdrawn: row(pk, makerspace=space, settled_at=None, created_at=made,
                                            withdrawn_at=withdrawn)
    edge = case.now - timedelta(minutes=5)
    table(patch, module.GuestPassInvite, *[offer(i, edge + step, None) for i, step in enumerate(STEPS)],
          *[offer(i + 3, case.now, edge + step) for i, step in enumerate(STEPS)])
    assert invoke(space, case.now) == 2, case.name
    assert settled == [0, 3], (case.name, settled)


def undecided(invoke, case, patch):
    from apps.makerspaces import membership_claim_reminders as module
    from apps.makerspaces import scheduled_scope
    from apps.payments import notifications_l5
    from apps.tenant_migration import gate_runtime
    payment = NS(subject_type=module.Payment.SubjectType.MEMBERSHIP_REQUEST, status=module.Payment.Status.PENDING,
                 makerspace_id=8)
    reminded = []
    patch.setattr(scheduled_scope, "live_space_ids", lambda name, *_rest: [8])
    patch.setattr(notifications_l5, "remind_claim", lambda item, week: reminded.append(("claim", item.pk, week)))
    patch.setattr(notifications_l5, "remind_confirmation",
                  lambda item, week: reminded.append(("confirmation", item.pk, week)))
    patch.setattr(gate_runtime, "fanout_tenant_write", lambda *a, **k: nullcontext(True))
    patch.setattr(module, "rbac", NS(scope_for_scheduled_work=lambda rows, **k: rows))
    patch.setattr(module, "bounded", NS(page=lambda rows, label: rows))
    patch.setattr(module, "rotation", NS(turn=lambda rows, label, limit: rows))
    week = case.now - timedelta(days=7)
    for model, status in ((module.PaymentClaim, module.PaymentClaim.Status.SUBMITTED),
                          (module.SettlementConfirmation, module.SettlementConfirmation.Status.AWAITING)):
        table(patch, model, *[row(i, status=status, payment=payment, created_at=week + step)
                              for i, step in enumerate(STEPS)])
    invoke(now=case.now, limit=10, counts={})
    # Due from the seventh day on, counted as week one.
    assert reminded == [("claim", 0, 1), ("claim", 1, 1), ("confirmation", 0, 1), ("confirmation", 1, 1)], (
        case.name, reminded)


class _Groups(Rows):
    """One notice per event: the grouped row is the notice itself, unread."""

    def values(self, *names):
        return self

    def annotate(self, **made):
        for item in self.rows:
            item.seen, item.latest = 0, item.created_at
        return self


def unseen(invoke, case, patch):
    from apps.notifications import escalation as module
    from apps.notifications.models_browser_alerts import NotificationEscalation
    from apps.notifications.models_inbox import NotificationInboxRow
    space = case.space()
    feature, event = next(iter(module.ESCALATING))
    notice = lambda pk, at: row(pk, makerspace=space, audience="staff", created_at=at, feature=feature, event=event,
                                event_key=str(pk), read_at=None)
    table(patch, NotificationEscalation)
    table(patch, NotificationInboxRow,
          *[notice(i, case.now - timedelta(minutes=30) + step) for i, step in enumerate(STEPS)],
          *[notice(i + 3, case.now - timedelta(hours=24) + step) for i, step in enumerate(STEPS)], kind=_Groups)
    # Old enough from thirty minutes on; too old from twenty-four hours on.
    assert sorted(item.pk for item in invoke(space, case.now)) == [0, 1, 5], case.name


CASES = dict((
    case_of("card_designs.wallet.push", "backed_off_voids", voids),
    case_of("card_designs.wallet.push", "backed_off_closed", closed),
    case_of("hardware_requests.manual_reminders", "recently_reminded", recent_reminders),
    case_of("maintenance.repairs.dispatch_sweep", "_record_kept_answers", kept_answers),
    case_of("makerspaces.guest_pass_sponsoring", "sweep_missed", missed_offers),
    case_of("makerspaces.membership_claim_reminders", "remind_undecided", undecided),
    case_of("notifications.escalation", "unseen_keys", unseen),
))
