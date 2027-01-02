"""Round 24A shard 07 (decisions 627, 760, 898): account-merge proof deadlines.

A merge intent lives until the stored ``expires_at`` and is dead FROM that instant (``now >= expires_at``, strict on the live side), whatever the tenant calendar says:

* ``account_merge._merge``                              a PROVED intent past its deadline is refused with ``proof_expired``; one microsecond earlier it passes the deadline check
                                                        (the stale preview digest is then what stops it, which shows the check was passed)
* ``views_account_merge.AccountMergePreviewView.get``   the preview is built while live and refused (``proof_expired``) from the deadline
* ``account_merge_passkey.passkey_options``             a credentials intent is closed (``proof_expired``) from the deadline; before it the password is checked (a wrong one is ``proof_failed``)
"""
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def _intent(case, **given):
    from apps.accounts.models_account_merge import AccountMergeIntent
    from tests.accounts.merge_helpers import person
    survivor, source = person("r24a-s-" + uuid4().hex[:10]), person("r24a-o-" + uuid4().hex[:10])
    return survivor, source, fill(AccountMergeIntent, survivor=survivor, source=source, expires_at=case.bounds[1], method="credentials", identifier_digest="d" * 64, **given)


def _code(exc):
    return exc.value.detail["code"]


def merge(invoke, case, patch):
    from apps.accounts.account_merge_eligibility import MergeRefused, PROOF_EXPIRED
    end = case.bounds[1]
    for at, expired in ((end - EDGE, False), (end, True)):  # before the deadline a LATER refusal (stale digest) stops the merge: only the deadline gate is observed
        survivor, _source, intent = _intent(case, state="proved")
        freeze(patch, at)
        with pytest.raises(MergeRefused) as error:
            invoke(survivor.pk, intent.pk, "stale-digest", "census-key")
        assert (_code(error) == PROOF_EXPIRED) is expired, (case.name, at, _code(error))


def preview(invoke, case, patch):
    from apps.accounts import views_account_merge as module
    from apps.accounts.account_merge_eligibility import MergeRefused, PROOF_EXPIRED
    end = case.bounds[1]
    for at, expired in ((end - EDGE, False), (end, True)):
        survivor, _source, intent = _intent(case, state="proved")
        freeze(patch, at)
        if expired:
            with pytest.raises(MergeRefused) as error:
                invoke(module.AccountMergePreviewView(), NS(user=survivor), intent.pk)
            assert _code(error) == PROOF_EXPIRED, (case.name, at)
        else:
            response = invoke(module.AccountMergePreviewView(), NS(user=survivor), intent.pk)
            assert response.data["expires_at"] == end, (case.name, at)


def passkey_options(invoke, case, patch):
    from apps.accounts.account_merge_eligibility import MergeRefused, PROOF_EXPIRED, PROOF_FAILED
    end = case.bounds[1]
    for at, expired in ((end - EDGE, False), (end, True)):
        survivor, _source, intent = _intent(case, state="started")
        freeze(patch, at)
        with pytest.raises(MergeRefused) as error:
            invoke(NS(user=survivor), intent.pk, "wrong-password-0")
        assert _code(error) == (PROOF_EXPIRED if expired else PROOF_FAILED), (case.name, at, _code(error))


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("accounts.account_merge", "_merge", merge),
    _case("accounts.views_account_merge", "AccountMergePreviewView.get", preview),
    _case("accounts.account_merge_passkey", "passkey_options", passkey_options),
))
DATABASE_CASES = set(CASES)
