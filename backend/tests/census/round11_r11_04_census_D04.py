"""Round 11 round-11 shard 04 (decision 832): backup schedule, adapter PIN lock, signup hold, reset claims, staff MFA grace.

Stored-instant rows run through ``liveness`` (``round11_r5_world``: a fresh persisted tenant per check, probe clocks ``end - 1us``,
``end``, ``end + 1us`` around the New York scenario day's end); the two grace rows are pure instant arithmetic asserted on every
scenario day:

* ``offsite_enqueue.eligible_archives``  an available archive is offered for off-site push while ``expires_at > now`` (strict)
* ``space_backup_schedule.due_spaces``  a space is due once its last nightly archive is older than 20 ELAPSED hours (``created_at < now - 20 h``)
* ``services_adapter_pin._check_pin``  a PIN is locked while ``locked_until > now`` (strict) and works the instant it passes
* ``services_registration_release._self_registration_is_releasable``  an unverified signup is releasable once
  ``self_registered_at <= now - 24 h`` (inclusive, elapsed hours)
* ``services_password_reset_drain.claim_pending_envelopes``  a CLAIMED envelope is re-claimable once its lease ``claim_expires_at <= now``
* ``mfa_grace.open_grace`` / ``account_merge_shell.open_grace``  the staff MFA grace is ``STAFF_MFA_GRACE`` (72 ELAPSED hours, not three
  wall days) from the instant it opens, whatever the DST shift of the three days after it
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import liveness, make, tenants
from tests.census.round11_r8_world_census_D04 import ZERO, new_user
from tests.census.scenarios_census_D04 import key

HOUR = timedelta(hours=1)
_ARCHIVE = make("apps.backup.models.BackupArchive", "expires_at", status="available", scope="deployment",
                completed_at=lambda tenant, value: value - timedelta(days=30))
_NIGHTLY = make("apps.backup.models.BackupArchive", "created_at", scope="makerspace", trigger="nightly", status="available",
                expires_at=lambda tenant, value: value + 30 * timedelta(days=1))
_SIGNUP = make("apps.accounts.models.User", "self_registered_at", username=lambda tenant, value: "r11-" + uuid4().hex[:12],
               email=lambda tenant, value: uuid4().hex[:12] + "@example.test")
_ENVELOPE = make("apps.accounts.models_password_reset.PasswordResetEnvelope", "claim_expires_at", status="claimed",
                 makerspace=None, user=lambda tenant, value: new_user("pr"), requested_at=lambda tenant, value: value - HOUR,
                 generation=1, email_normalized="census@example.test")


def _primed(case):
    """The release module needs ``services_registration`` fully loaded first (a circular import otherwise)."""
    def run(scenario, patch):
        import apps.accounts.services_registration  # noqa: F401
        return case(scenario, patch)
    return run


def _nightly_interval():
    from apps.backup.space_backup_schedule import NIGHTLY_INTERVAL
    return NIGHTLY_INTERVAL


def _signup_ttl():
    from apps.accounts.services_registration import SELF_REGISTRATION_HOLD_TTL
    return SELF_REGISTRATION_HOLD_TTL


def _pin(tenant, value):
    from apps.devices.services_adapter_core import credential_digest
    from apps.devices.models import AdapterCredential
    user = new_user("pin")
    row = fill(AdapterCredential, tenant.ctx, makerspace=tenant.space, user=user, kind="pin", locked_until=value,
               digest=credential_digest(tenant.space.pk, "pin", "123456", user_id=user.pk))
    return row


def _archives(invoke, tenant, at, row):
    # The newest good archive of a scope never expires (commit c08e44f14), so the archive under test gets a newer one.
    from apps.backup.models import BackupArchive
    if not BackupArchive.objects.filter(completed_at__gt=row.expires_at + timedelta(days=300)).exists():
        newer = row.expires_at + timedelta(days=400)
        fill(BackupArchive, {}, scope="deployment", status="available", expires_at=newer, completed_at=newer)
    return invoke(at)


def _due(invoke, tenant, at, row):
    return invoke(at, limit=100)


def _locked(invoke, tenant, at, row):
    return [row.pk] if invoke(tenant.space, row.user_id, "123456", at) == "locked" else []


def _releasable(invoke, tenant, at, row):
    return [row.pk] if invoke(row, at) else []


def _claimed(invoke, tenant, at, row):
    return [claim.envelope_id for claim in invoke(now=at, batch_size=100)]


def grace_arithmetic(invoke, case, patch):
    from apps.accounts.login_security_contract import STAFF_MFA_GRACE
    assert STAFF_MFA_GRACE == timedelta(hours=72)
    own = tenants(mk_world(case))[0]
    survivor = new_user("grace")
    assert invoke(survivor, {"grace_opens": True}, case.now) is True, case.name
    from apps.accounts.models_mfa_grace import StaffMfaGrace
    row = StaffMfaGrace.objects.get(user=survivor)
    assert row.ends_at - row.started_at == STAFF_MFA_GRACE and row.started_at == case.now, case.name
    assert invoke(survivor, {"grace_opens": True}, case.now + HOUR) is False, case.name  # never a second grace
    assert invoke(new_user("none"), {"grace_opens": False}, case.now) is False, case.name


def mfa_grace(invoke, case, patch):
    from unittest import mock

    from apps.accounts.login_security_contract import STAFF_MFA_GRACE
    from apps.accounts.models_mfa_grace import StaffMfaGrace
    user = new_user("mfa")
    with mock.patch("apps.accounts.mfa_grace._due", return_value=True):
        row = invoke(user, now=case.now)
        assert row.started_at == case.now and row.ends_at == case.now + STAFF_MFA_GRACE, case.name
        assert invoke(user, now=case.now + HOUR).pk == row.pk, case.name  # idempotent: the first grace stands
    assert StaffMfaGrace.objects.filter(user=user).count() == 1, case.name


_B = "backup.offsite_enqueue"
_S = "backup.space_backup_schedule"
_P = "devices.services_adapter_pin"
_R = "accounts.services_registration_release"
_D = "accounts.services_password_reset_drain"
CASES = {
    key(_B, "eligible_archives"): liveness(key(_B, "eligible_archives"), ((_ARCHIVE, "live_gt", ZERO),), _archives, scoped=False),
    key(_S, "due_spaces"): liveness(key(_S, "due_spaces"), ((_NIGHTLY, "due_lt", _nightly_interval),), _due, scoped=False,
                                    expect=lambda row: row.makerspace_id),
    key(_P, "_check_pin"): liveness(key(_P, "_check_pin"), ((_pin, "live_gt", ZERO),), _locked, scoped=False),
    key(_R, "_self_registration_is_releasable"): _primed(liveness(
        key(_R, "_self_registration_is_releasable"), ((_SIGNUP, "due_lte", _signup_ttl),), _releasable, scoped=False)),
    key(_D, "claim_pending_envelopes"): liveness(
        key(_D, "claim_pending_envelopes"), ((_ENVELOPE, "due_lte", ZERO),), _claimed, scoped=False, per_probe=True,
        expect=lambda row: row.pk),
    key("accounts.account_merge_shell", "open_grace"): callable_case(key("accounts.account_merge_shell", "open_grace"), grace_arithmetic),
    key("accounts.mfa_grace", "open_grace"): callable_case(key("accounts.mfa_grace", "open_grace"), mfa_grace),
}
DATABASE_CASES = set(CASES)
