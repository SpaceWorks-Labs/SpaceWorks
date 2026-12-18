"""Round 13 shard 09 (decisions 832, 898): lock-out alert throttle and the card photo-batch sweeps - stored-instant ``liveness`` rows.

Same probe clocks and tenant-per-check discipline as shard 01, the workers replaced by shard 02's recorder:

* ``security_alerts.account_locked``  a new lock-out alert is queued only when no lock-out alert has ``sent_at >= now - 1 ELAPSED hour`` (inclusive: still suppressed AT the window end)
* ``photo_batch_apply.expire_stalled``  an ``applying`` batch reaches ``_resume`` once ``expires_at <= now`` (inclusive)
* ``photo_batch.purge_expired_batches``  an unfinished batch holding photo files reaches ``_drop_objects`` once ``expires_at <= now`` (inclusive)
"""
from datetime import timedelta

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r13_02_census_D04 import _swept
from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)
_BATCH = "apps.card_designs.models_cutout.CardPhotoBatch"
_APPLYING = make(_BATCH, "expires_at", state="applying", kind="member_card")
_DRAFT = make(_BATCH, "expires_at", state="draft", kind="member_card")


def _with_photo(tenant, value):
    from apps.card_designs.models_cutout import CardPhotoBatchItem
    batch = _DRAFT(tenant, value)
    fill(CardPhotoBatchItem, tenant.ctx, batch=batch, position=1, file_key="census/photo")
    return batch


def _lockout(tenant, value):
    from apps.accounts.security_alerts import ALERT_LOCKOUT
    return make("apps.accounts.models_login_risk.SecurityAlert", "sent_at", kind=ALERT_LOCKOUT,
                expires_at=lambda t, v: v + 30 * DAY)(tenant, value)


def _locked(invoke, tenant, at, row):
    from unittest import mock
    with mock.patch("apps.accounts.security_alerts.create", return_value=None) as create:
        invoke(tenant.actor)
    return [row.pk] if create.called else []


_A, _P, _B = "accounts.security_alerts", "card_designs.photo_batch_apply", "card_designs.photo_batch"
CASES = {
    key(_A, "account_locked"): liveness(key(_A, "account_locked"), ((_lockout, "due_lt", timedelta(hours=1)),), _locked,
                                        scoped=False, per_probe=True),
    key(_P, "expire_stalled"): liveness(key(_P, "expire_stalled"), ((_APPLYING, "due_lte", ZERO),),
                                        _swept("apps.card_designs.photo_batch_apply._resume"), scoped=False, per_probe=True),
    key(_B, "purge_expired_batches"): liveness(key(_B, "purge_expired_batches"), ((_with_photo, "due_lte", ZERO),),
                                               _swept("apps.card_designs.photo_batch._drop_objects"), scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES)
