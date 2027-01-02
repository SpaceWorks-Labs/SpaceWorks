"""Round 24A shard 21 (decisions 627, 760, 898): mail retry re-arming.

``mail_retry_policy.may_rearm``, which ``rearm_rejected_configuration`` asks, allows a retry of a rejected-configuration mail only once its backoff is over: while ``email_retry_at > now`` (strict) it stays held, AT ``email_retry_at`` it is allowed and re-armed
(``email_retryable = True``, backoff cleared) when every receipt is released and a NEWER accepted transport test exists (``created_at > log.updated_at``, append-only audit).
"""
from datetime import date

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def rearm(invoke, case, patch):
    from apps.audit import services as audit
    from apps.integrations.mail_providers import budget_config
    from apps.integrations.mail_retry_policy import rearm_rejected_configuration
    from apps.integrations.models import EmailLog
    from apps.operations.models import CloudEmailBudgetAccount, CloudEmailReservation
    patch.setattr(budget_config, "free_profile", lambda: True)
    end = case.bounds[1]
    for at, rearmed in ((end - EDGE, False), (end, True)):
        world = mk_world(case)
        log = fill(EmailLog, world.ctx, makerspace=world.space, status=EmailLog.Status.FAILED, email_retryable=False, email_retry_at=end)
        stamp(log, updated_at=case.bounds[0])
        log.refresh_from_db()
        fill(CloudEmailReservation, world.ctx, account=fill(CloudEmailBudgetAccount), log=log, attempt_key="census-" + str(log.pk), provider="resend", day=date(2024, 1, 1),
             month=date(2024, 1, 1), recipients=1, state="released")
        audit.record(world.actor, "email.transport_tested", makerspace=world.space, target=world.space, meta={"accepted": True})
        freeze(patch, at)
        assert invoke(log) is rearmed, (case.name, at)  # strict: held while email_retry_at > now
        assert rearm_rejected_configuration(log) is rearmed, (case.name, at)
        after = EmailLog.objects.get(pk=log.pk)
        assert (after.email_retryable, after.email_retry_at) == ((True, None) if rearmed else (False, end)), (case.name, at)


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((_case("integrations.mail_retry_policy", "may_rearm", rearm),))
DATABASE_CASES = set(CASES)
