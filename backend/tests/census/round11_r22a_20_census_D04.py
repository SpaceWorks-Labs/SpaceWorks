"""Round 22A shard 20 (decisions 627, 760, 898): account merge proofs.

The proof life is an ELAPSED 10 minutes, never a tenant day, so each proof is the exact microsecond rule on persisted merge intents between two real people (``tests.accounts.merge_helpers``); the two
emailed codes are captured from the real mail dispatch seam.

* ``account_merge_proofs.start``   an intent expires ``TTL`` (10 min) after the clock
* ``account_merge_proofs.resend``  a code resends while ``now < expires_at`` (strict); AT the instant the intent is expired
* ``account_merge_proofs.prove``   the two codes prove the intent while ``now < expires_at`` (strict)
* ``account_merge_proofs.cancel``  ``cancelled_at`` is the clock and an open intent closes
"""
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest
from django.conf import settings

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def _world(patch):
    """``(survivor, source, outbox, start)`` with the mail seam captured; ``start(at)`` opens an email-codes intent at ``at``."""
    from apps.accounts.account_merge_proofs import TTL, start as start_intent
    from apps.accounts.models_account_merge import AccountMergeIntent
    from tests.accounts.merge_helpers import converted, person
    from tests.accounts.mfa_helpers import _TEST_KEY
    if not settings.API_CLIENT_ENC_KEY:
        patch.setattr(settings, "API_CLIENT_ENC_KEY", _TEST_KEY)
    outbox = []
    patch.setattr("apps.integrations.dispatch.dispatch_email", lambda **kwargs: outbox.append(kwargs) or NS(status="sent"))
    name = "r22a-" + uuid4().hex[:8]
    survivor, source = person(name + "-s"), converted(name + "-c")

    def start(at):
        freeze(patch, at)
        return start_intent(survivor, source.username, AccountMergeIntent.Method.EMAIL_CODES)
    return survivor, source, outbox, start, TTL


def start_case(invoke, case, patch):
    from apps.accounts.models_account_merge import AccountMergeIntent
    survivor, source, _, _, TTL = _world(patch)
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        freeze(patch, at)
        intent = invoke(survivor, source.username, AccountMergeIntent.Method.EMAIL_CODES)
        assert AccountMergeIntent.objects.get(pk=intent.pk).expires_at == at + TTL, (case.name, at)  # elapsed 10 minutes


def resend_case(invoke, case, patch):
    from apps.accounts.account_merge_proofs import MergeRefused
    end = case.bounds[1]
    for at, live in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        survivor, _, _, start, TTL = _world(patch)
        intent = start(end - TTL)  # expires exactly at ``end``
        freeze(patch, at)
        if live:
            assert invoke(survivor, intent.pk).resends == 1, (case.name, at)
        else:
            with pytest.raises(MergeRefused):
                invoke(survivor, intent.pk)


def prove_case(invoke, case, patch):
    from apps.accounts.account_merge_proofs import MergeRefused
    from tests.accounts.merge_helpers import codes_to
    end = case.bounds[1]
    for at, live in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        survivor, source, outbox, start, TTL = _world(patch)
        intent = start(end - TTL)
        data = {"survivor_code": codes_to(outbox, survivor.email, "survivor")[-1], "source_code": codes_to(outbox, source.email, "source")[-1]}
        freeze(patch, at)
        if live:
            assert invoke(survivor, intent.pk, data).state == "proved", (case.name, at)
        else:
            with pytest.raises(MergeRefused):
                invoke(survivor, intent.pk, data)  # strict: AT expires_at the request is dead


def cancel_case(invoke, case, patch):
    from apps.accounts.models_account_merge import AccountMergeIntent
    end = case.bounds[1]
    survivor, _, _, start, _ = _world(patch)
    intent = start(end - EDGE)
    freeze(patch, end)
    invoke(survivor, intent.pk)
    row = AccountMergeIntent.objects.get(pk=intent.pk)
    assert (row.state, row.cancelled_at) == ("cancelled", end), case.name


def _case(name, run):
    operation = key("accounts.account_merge_proofs", name)
    return operation, callable_case(operation, run)


CASES = dict((_case("start", start_case), _case("resend", resend_case), _case("prove", prove_case), _case("cancel", cancel_case)))
DATABASE_CASES = set(CASES)
