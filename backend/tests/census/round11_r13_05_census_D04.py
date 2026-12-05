"""Round 13 shard 05 (decisions 832, 898): security-alert recovery and the Apple revocation sweep - which rows reach the worker.

Same probe clocks and tenant-per-check discipline as shard 01, the worker replaced by shard 02's recorder:

* ``security_alert_delivery.recover``  a ``retry`` alert is handed back to ``deliver`` once ``delivery_retry_at <= now`` (inclusive)
* ``apple_revocation.sweep_revocations``  a pending revocation reaches ``revoke_one`` once ``next_attempt_at <= now`` (inclusive) OR its
  ``created_at <= now - 80 ELAPSED days`` (inclusive: the 80-day backstop is a ``timedelta``, never a calendar span)
"""
from datetime import timedelta

from tests.census.round11_r13_02_census_D04 import _swept
from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)
_ALERT = make("apps.accounts.models_login_risk.SecurityAlert", "delivery_retry_at", delivery_state="retry",
              sent_at=lambda tenant, value: value - 2 * DAY, expires_at=lambda tenant, value: value + 30 * DAY)
_REVOCATION = make("apps.accounts.models_account_purge.AppleRevocation", "next_attempt_at")
_BACKSTOP = make("apps.accounts.models_account_purge.AppleRevocation", "created_at",
                 next_attempt_at=lambda tenant, value: value + 400 * DAY)

_A, _V = "accounts.security_alert_delivery", "accounts.apple_revocation"
CASES = {
    key(_A, "recover"): liveness(key(_A, "recover"), ((_ALERT, "due_lte", ZERO),),
                                 _swept("apps.accounts.security_alert_delivery.deliver"), scoped=False, per_probe=True),
    key(_V, "sweep_revocations"): liveness(key(_V, "sweep_revocations"), ((_REVOCATION, "due_lte", ZERO), (_BACKSTOP, "due_lte", 80 * DAY)),
                                           _swept("apps.accounts.apple_revocation.revoke_one"), scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES)
