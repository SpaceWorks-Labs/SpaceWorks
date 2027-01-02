"""Round 24A shard 14 (decisions 627, 760, 898): space SMTP probe stamp and the outbox flush window.

* ``mail_providers.probe_space.probe_space_smtp``  an accepted probe is stamped ``verified_at = now`` (the clock instant, handed to ``mark_verified`` and persisted on the space); a refused one stamps nothing
* ``management.commands.flush_email_outbox.Command.handle``  failed / sending rows are retried when ``updated_at >= now - max_age_hours`` (INCLUSIVE, elapsed hours); one microsecond older is left
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def probe(invoke, case, patch):
    from apps.integrations import email, space_smtp_gate
    from apps.integrations.mail_providers import probe_space as module
    marks = []
    patch.setattr(space_smtp_gate, "own_smtp_in_use", lambda space: True)
    patch.setattr(space_smtp_gate, "mark_verified", lambda space, now: marks.append(now))
    patch.setattr(email, "makerspace_mail_connection", lambda space, skip_smtp_gate=False: (object(), "from@example.test"))
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        for sends, accepted in ((1, True), (0, False)):
            world = mk_world(case)
            patch.setattr(module, "EmailMultiAlternatives", lambda **kw: NS(send=lambda fail_silently=False: sends))
            freeze(patch, at)
            marks.clear()
            result = invoke(actor=world.actor, makerspace=world.space, recipient="probe@example.test")
            assert result.accepted is accepted and result.verified_at == (at if accepted else None), (case.name, at, sends)
            assert marks == ([at] if accepted else []), (case.name, at, sends)


def flush(invoke, case, patch):
    from apps.integrations.management.commands import flush_email_outbox as module
    from apps.integrations.models import EmailLog
    world = mk_world(case)
    at, hours = case.bounds[1], 6
    retried = []
    patch.setattr(module, "retry_email_log", lambda actor, log: retried.append(log.pk))
    kept = fill(EmailLog, world.ctx, makerspace=world.space, status=EmailLog.Status.FAILED, text_body="census")
    left = fill(EmailLog, world.ctx, makerspace=world.space, status=EmailLog.Status.FAILED, text_body="census")
    stamp(kept, updated_at=at - timedelta(hours=hours))
    stamp(left, updated_at=at - timedelta(hours=hours) - EDGE)
    freeze(patch, at)
    invoke(module.Command(), max_age_hours=hours, limit=50)
    assert kept.pk in retried and left.pk not in retried, case.name  # inclusive window of elapsed hours


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("integrations.mail_providers.probe_space", "probe_space_smtp", probe),
    _case("integrations.management.commands.flush_email_outbox", "Command.handle", flush),
))
DATABASE_CASES = set(CASES)
