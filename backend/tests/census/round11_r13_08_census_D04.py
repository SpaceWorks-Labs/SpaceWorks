"""Round 13 shard 08 (decisions 832, 898): saved-details object cleanup and retired messaging credentials - stored-instant ``liveness`` rows.

Same probe clocks and tenant-per-check discipline as shard 01:

* ``lifecycle.run_object_cleanup``  a cleanup receipt runs once ``next_attempt_at <= now`` (inclusive; object deletion replaced by a no-op)
* ``messaging.senders.wipe_retired_credentials``  a retired credential is wiped once ``retired_at < now - 14 ELAPSED days`` (strict)

``lifecycle.expire_intents_and_receipts`` is NOT here: a pending intent needs a sealed envelope, an open account fence epoch and an active account key (a DB trigger checks all
three), and the key broker refuses inside a transaction - it needs a ``transaction=True`` module world (see D04-R13.md).
"""
from datetime import timedelta
from unittest import mock

from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO, effect
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)
_CLEANUP = make("apps.accounts.saved_details.models.SavedDetailsObjectCleanup", "next_attempt_at", object_keys=lambda tenant, value: [])
_CREDENTIAL = make("apps.integrations.models_messaging_settings.MessagingSenderCredential", "retired_at", webhook_secret="sealed")


def _cleanup(invoke, tenant, at, row):
    with mock.patch("apps.accounts.saved_details.storage.delete_keys", return_value=None):
        invoke(row.pk)


def _cleaned(row):
    return row.completed_at is not None


def _wipe(invoke, tenant, at, row):
    invoke()


def _wiped(row):
    return row.wiped_at is not None and row.webhook_secret == ""


_L, _S = "accounts.saved_details.lifecycle", "integrations.messaging.senders"
CASES = {
    key(_L, "run_object_cleanup"): liveness(key(_L, "run_object_cleanup"), ((_CLEANUP, "due_lte", ZERO),), effect(_cleanup, _cleaned),
                                            scoped=False, per_probe=True),
    key(_S, "wipe_retired_credentials"): liveness(key(_S, "wipe_retired_credentials"), ((_CREDENTIAL, "due_lt", 14 * DAY),),
                                                  effect(_wipe, _wiped), scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES)
