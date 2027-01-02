"""Round 15 lane A shard 12 (decisions 760, 898, orchestrator 951): the photo-batch finish stamp.

``photo_batch_apply._finish`` closes an applying batch and stamps ``applied_at`` with the instant it ran (microsecond exact: one microsecond before / at / after the New York midnight of the
scenario day), never a day. Object deletion is a recorder (bytes are not the subject); the batch row, the state change and the audit are real.
"""
from unittest import mock

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r5_world_census_D04 import freeze, make, tenants
from tests.census.scenarios_census_D04 import EDGE, key

_BATCH = "apps.card_designs.models_cutout.CardPhotoBatch"


def finish(invoke, case, patch):
    from apps.card_designs.models_cutout import CardPhotoBatch
    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        own = tenants(mk_world(case))[0]
        batch = make(_BATCH, "expires_at", state="applying", kind="member_card")(own, end)
        freeze(patch, at)
        with mock.patch("apps.card_designs.photo_batch_apply._drop_objects"):
            invoke(batch)
        fresh = CardPhotoBatch.objects.get(pk=batch.pk)
        assert fresh.state == CardPhotoBatch.State.DONE and fresh.applied_at == at, (case.name, at)


_P = "card_designs.photo_batch_apply"
CASES = {key(_P, "_finish"): callable_case(key(_P, "_finish"), finish)}
DATABASE_CASES = set(CASES)
