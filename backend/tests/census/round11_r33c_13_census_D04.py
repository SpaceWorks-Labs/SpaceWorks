"""Round 33 lane C, shard 13 (decisions 627, 760, 1016): event reimbursements - award offer deadline, due work items and retry backoff.

The world is ``round11_r26b_world_reimb_census_D04.reimb_world`` (the ``make_world`` pytest fixture of ``tests/event_reimbursements/conftest.py`` as a plain function; the conftest is NOT changed): a Travel-support space, a finance manager, a member, a published event, an enabled programme and its funded pool, built with the clock frozen at the scenario day start. The offer comes from ``helpers.requested`` and the real
``award_workflow.decide``; every effect is read from the stored award / work item. These run in autocommit (``TRANSACTIONAL_CASES``) exactly like the module's own suite.

* ``projections.member_summary``     ``accept_award`` is offered to the member while ``now < award.accept_by`` (strict): present at ``accept_by - 1us``, gone at ``accept_by``
* ``tasks.sweep_deadlines_task``     a pending work item is swept once ``due_at <= now`` (inclusive): untouched at ``due_at - 1us``, done and the unanswered offer expired at ``due_at``
* ``tasks.sweep_admitted``           driven through ``sweep_one`` with the work item: refused while ``work.due_at > now``, run (item done) from ``due_at``
* ``tasks.defer_failed_work``        a failed item is retried ``min(60, 5 * 2 ** min(attempts, 4))`` ELAPSED minutes after the call (attempt 1 -> 10, 2 -> 20, 3 -> 40, 4+ -> 60)
"""
from datetime import timedelta

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r26b_world_reimb_census_D04 import fresh, reimb_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

MINUTE = timedelta(minutes=1)


def _world(patch, at):
    """``reimb_world`` with every setting it patches DEFINED first.

    The world patches deployment settings with ``patch.setattr(settings, name, value, raising=False)``; for a name this deployment never defined, monkeypatch's undo does
    ``delattr`` on Django's lazy settings and fails at teardown ("'Settings' object has no attribute ..."). Defining the absent names with the very value the world is about to set gives
    monkeypatch an original to restore, and changes nothing the code reads: the world sets the same values for every case that needs them.
    """
    import base64
    from cryptography.fernet import Fernet
    from django.conf import settings
    for name, value in (("PII_ENCRYPTION_ENABLED", False), ("PII_KEY_BROKER", "local"), ("PII_MASTER_KEY", Fernet.generate_key().decode()), ("PII_SEARCH_HASH_KEY", ""),
                        ("EVENT_PAYOUT_ENABLED_TEMPLATES", (("IN", "cash"), ("IN", "bank_transfer"))), ("EVENT_PAYOUT_TENANT_POLICIES", {}),
                        ("EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION", 1), ("EVENT_REGISTRATION_CREDENTIAL_KEYS", {"1": base64.b64encode(b"r" * 32).decode()}),
                        ("EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY", base64.b64encode(b"d" * 32).decode())):
        if not hasattr(settings, name):
            setattr(settings, name, value)
    return reimb_world(patch, at)


def _offer(patch, case):
    """A world with one OFFERED award (the member has not answered) and its pending work item."""
    from apps.event_reimbursements import award_workflow
    from apps.event_reimbursements.models import GrantAward, ReimbursementWorkItem
    from tests.event_reimbursements.conftest import cmd
    from tests.event_reimbursements.helpers import requested
    world = _world(patch, case.bounds[0])  # lane R26B's plain-function port of make_world, built at the scenario day start
    grant = requested(world)
    world.pool.refresh_from_db()
    fresh(world)
    award_workflow.decide(request=world.finance, event_id=world.event.pk, request_id=grant.pk,
                          data=cmd(grant.version, outcome="award", amount_minor=10000, currency="INR", reason_code="need_based",
                                   expected_award_version=None, expected_pool_version=world.pool.version))
    award = GrantAward.objects.get(request=grant)
    work = ReimbursementWorkItem.objects.get(award=award, state="pending")
    return world, grant, award, work


def member_summary(invoke, case, patch):
    world, _grant, award, _work = _offer(patch, case)
    for at, offered in ((award.accept_by - EDGE, True), (award.accept_by, False)):
        freeze(patch, at)
        summary = invoke(world.event, world.owner)
        assert ("accept_award" in summary["allowed_actions"]) is offered, (case.name, at, summary["allowed_actions"])


def sweep_deadlines(invoke, case, patch):
    from apps.event_reimbursements.models import GrantAward, ReimbursementWorkItem
    world, _grant, award, work = _offer(patch, case)
    for at, swept in ((work.due_at - EDGE, False), (work.due_at, True)):
        freeze(patch, at)
        invoke()
        state = ReimbursementWorkItem.objects.get(pk=work.pk).state
        assert (state != "pending") is swept, (case.name, at, state)
    assert GrantAward.objects.get(pk=award.pk).state == "expired", (case.name, "the unanswered offer lapses with its sweep")


def sweep_admitted(invoke, case, patch):
    from apps.event_reimbursements.models import ReimbursementWorkItem
    from apps.event_reimbursements.tasks import sweep_one
    world, _grant, award, work = _offer(patch, case)
    for at, ran in ((work.due_at - EDGE, False), (work.due_at, True)):
        freeze(patch, at)
        sweep_one(event_id=world.event.pk, award_id=award.pk, work_id=work.pk)
        state = ReimbursementWorkItem.objects.get(pk=work.pk).state
        assert (state == "done") is ran, (case.name, at, state)


def defer_failed(invoke, case, patch):
    from apps.event_reimbursements.models import ReimbursementWorkItem
    world, _grant, _award, work = _offer(patch, case)
    end = case.bounds[1]
    for attempts, minutes in ((1, 10), (2, 20), (3, 40), (4, 60), (5, 60)):
        freeze(patch, end)
        invoke(work.pk)
        row = ReimbursementWorkItem.objects.get(pk=work.pk)
        assert (row.attempts, row.due_at) == (attempts, end + minutes * MINUTE), (case.name, attempts, row.attempts, row.due_at)


_K = (("projections", "member_summary", member_summary), ("tasks", "sweep_deadlines_task", sweep_deadlines), ("tasks", "sweep_admitted", sweep_admitted),
      ("tasks", "defer_failed_work", defer_failed))
CASES = {key("event_reimbursements." + module, name): callable_case(key("event_reimbursements." + module, name), fn) for module, name, fn in _K}
TRANSACTIONAL_CASES = frozenset(CASES)
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
