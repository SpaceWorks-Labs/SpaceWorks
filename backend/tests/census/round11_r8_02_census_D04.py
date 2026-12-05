"""Round 11 round-8 shard 02 (decision 832): member-account and membership-admission SWEEPS from one table.

Both sources decide on a stored deadline with ``<= now`` (due AT the instant, ``due_lte``) and MOVE the row they handled, so
each check uses a fresh row per probe clock and the verdict is that row's own state (``effect``):

* ``account_purge.purge_deleted_accounts``    ``deletion_purge_after <= now`` -> ``account_purged_at`` is stamped
* ``membership_admission_payments.sweep_admissions``  an open admission with ``expires_at <= now`` -> state ``expired``
  (an admission that is already terminal is never touched)

Crediting the Celery wrapper ``accounts.tasks.purge_deleted_accounts_task`` and its Beat entry follows from the first row
(``adapters/d04_family.py`` credits a thin wrapper through its proved target).
"""
from datetime import timedelta

from cryptography.fernet import Fernet
from django.conf import settings
from django.utils import timezone

from tests.census.round11_r8_world_census_D04 import ZERO, effect, liveness, new_user
from tests.census.scenarios_census_D04 import key

_KEY = Fernet.generate_key().decode()


def _clock(patch, at):
    patch.setattr(timezone, "now", lambda: at)
    patch.setattr(settings, "API_CLIENT_ENC_KEY", _KEY, raising=False)


def _archived(tenant, value, *, kind="member"):
    from apps.accounts.models import User
    user = new_user("r8-purge")
    User.objects.filter(pk=user.pk).update(
        account_kind=kind, is_active=False, deletion_requested_at=value - timedelta(days=91), deletion_purge_after=value)
    user.refresh_from_db()
    return user


def _admission(tenant, value, *, state="requested"):
    from apps.makerspaces.models import MembershipRequest
    return MembershipRequest.objects.create(user=new_user("r8-adm"), makerspace=tenant.space, kind="request", state=state,
                                            admission_managed=True, expires_at=value)


def _run_purge(invoke, tenant, at, row):
    invoke()


def _run_sweep(invoke, tenant, at, row):
    invoke(now=at)


_TABLE = (
    ("accounts.account_purge", "purge_deleted_accounts",
     ((_archived, "due_lte", ZERO),),
     effect(_run_purge, lambda row: row.account_purged_at is not None)),
    ("makerspaces.membership_admission_payments", "sweep_admissions",
     ((_admission, "due_lte", ZERO),),
     effect(_run_sweep, lambda row: row.state == "expired")),
)

CASES = {}
for _module, _name, _checks, _call in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call, scoped=False, per_probe=True, clock=_clock)
DATABASE_CASES = set(CASES)
