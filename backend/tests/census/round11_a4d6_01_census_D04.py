"""D04 proofs for operations that were new in the 1.0.0 fixes, over rows in memory.

* ``photo_batch._claim_expired``  closes a draft the sweep chose; one that went APPLYING after the read keeps its photos
* ``preflight._check_uploads_being_checked``  an upload up to 24 elapsed hours old stops a move, an older one does not
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_r40a_00_census_D04 import STEPS, Rows, case_of, freeze, no_db, nothing, row, table


def claimed_batch(invoke, case, patch):
    from apps.card_designs import photo_batch as module
    State = module.CardPhotoBatch.State
    no_db(patch)
    freeze(case, patch)
    patch.setattr(module, "hold_space", nothing)
    for step in STEPS:  # the sweep has compared the instant; the claim decides by the state alone
        for now_is, closed, after in ((State.DRAFT, True, State.CANCELLED), (State.APPLYING, False, State.APPLYING)):
            kept = row(1, makerspace_id=2, state=now_is, expires_at=case.now + step)
            other = row(9, makerspace_id=2, state=State.DRAFT, expires_at=case.now + step)
            table(patch, module.CardPhotoBatch, kept, other)
            assert invoke(NS(pk=1, makerspace_id=2, state=State.DRAFT)) is closed, (case.name, step)
            assert (kept.state, other.state) == (after, State.DRAFT), (case.name, step)
        assert invoke(NS(pk=1, makerspace_id=2, state=State.DONE)) is True, case.name


def fresh_uploads(invoke, case, patch):
    from apps.tenant_migration import preflight as module
    freeze(case, patch)
    for step, waits in zip(STEPS, (False, True, True)):  # 24 elapsed hours, also over a clock change
        upload = row(1, created_at=case.now - timedelta(hours=24) + step)
        patch.setattr(module, "being_checked", lambda space_id, upload=upload: [Rows(), Rows(upload)] if space_id == 7 else [])
        try:
            invoke(NS(pk=7))
            refused = None
        except module.SourcePreflightError as exc:
            refused = exc.check
        assert refused == ("uploads_being_checked" if waits else None), (case.name, step)


CASES = dict((
    case_of("card_designs.photo_batch", "_claim_expired", claimed_batch),
    case_of("tenant_migration.preflight", "_check_uploads_being_checked", fresh_uploads),
))
