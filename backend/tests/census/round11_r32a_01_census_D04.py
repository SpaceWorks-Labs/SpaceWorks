"""Round 32A shard 01 (decisions 627, 760, 1016): PLATFORM (UTC) analytics builders, differentially, on the superadmin context.

Platform periods are UTC by design (``reports_platform_*`` say so in their own ``definition``), so the probe instants are the scenario's
New York day bounds read as plain instants: a row is in the window exactly when ``start <= t < end`` (``apply_range`` / ``in_window``).

* ``reports_mobile_platform.global_app_registrations``       global ``NativeAppRegistration.created_at``
* ``reports_mobile_platform.platform_attestation_outcomes``  ``AttestationVerificationLog.created_at``
* ``reports_platform_services._outcomes`` / ``build_platform_services``  ``EmailLog.created_at`` (UTC day cohort)
* ``reports_platform_usage.build_platform_usage``            a global app registration and a tenant ``Device`` (``created_at``)
* ``reports_r2_profiles.build_platform_profile_adoption``    per COLUMN: ``claimed_at`` / ``changed_at`` / profile ``created_at`` in ``[start, end)``
* ``platform_insights.platform_insights``                    the 1-day growth window ``[UTC midnight of now, now)`` on ``User.date_joined``
* ``platform_overview_money._ledger_rows``                   ledger ``entry_date`` is counted from the window's first UTC day to the day holding ``end - 1us``
"""
from collections import defaultdict
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r22b_world_census_D04 import HALF_OPEN, window_case
from tests.census.round11_r26b_world_census_D04 import EDGE, column_case, fill, stamp
from tests.census.round11_r5_world_census_D04 import make, mk_world, tenants
from tests.census.round11_r8_world_census_D04 import new_user
from tests.census.scenarios_census_D04 import key

_REGISTRATION = "apps.accounts.models_devices.NativeAppRegistration"


def stored(model_path, field, **extra):
    build = make(model_path, field, **extra)
    return lambda tenant, at, i: build(tenant, at)


def platform_context(tenant):
    """One active superadmin context per tenant world (the same private view factory the platform views use)."""
    if not hasattr(tenant, "platform_ctx"):
        from apps.accounts.models import User
        from apps.operations.platform_scope import _platform_context_for_view
        from tests.return_helpers import make_user
        actor = make_user("r32a-" + uuid4().hex[:10], role=User.Role.SUPERADMIN, access_status=User.AccessStatus.ACTIVE)
        tenant.platform_actor = actor
        tenant.platform_ctx = _platform_context_for_view(NS(user=actor))
    return tenant.platform_ctx


def platform_range(invoke, tenant, window):
    return invoke(platform_context=platform_context(tenant), date_range=window)


def outcomes(invoke, tenant, window):
    from apps.integrations.models_email import EmailLog
    return list(invoke(EmailLog.objects.all(), "email", date_range=window))


GLOBAL_REGISTRATION = stored(_REGISTRATION, "created_at", makerspace=None, app_id=lambda t, v: "app." + uuid4().hex[:10])
EMAIL = stored("apps.integrations.models_email.EmailLog", "created_at")
DEVICE = stored("apps.devices.models_identity.Device", "created_at")
ATTESTATION = stored("apps.accounts.models_activity.AttestationVerificationLog", "created_at")


def handle(tenant, at, i):
    from apps.makerspaces.models_profiles import PublicHandle
    row = PublicHandle.objects.create(user=new_user(), handle="r32a" + uuid4().hex[:10], changed_at=at)
    return stamp(row, claimed_at=at)


def profile(tenant, at, i):
    from apps.makerspaces.models_account_profile import AccountProfile
    return stamp(AccountProfile.objects.create(user=new_user()), created_at=at)


def adoption_call(invoke, tenant, window, case):
    return invoke(platform_context=platform_context(tenant), date_range=window)


def adoption_view(result):
    return {row["metric"]: row["value"] for row in result.records}


def joined(tenant, at, i):
    return stamp(new_user(), date_joined=at)


def insights_probes(case):
    midnight = datetime.combine(case.now.astimezone(UTC).date(), time.min, tzinfo=UTC)
    return (midnight - EDGE, midnight, case.now - EDGE, case.now)


def insights_call(invoke, tenant, window, case):
    platform_context(tenant)
    return invoke(tenant.platform_actor, days=1, now=case.now)


def insights_view(result):
    return {"accounts": sum(row["accounts"] for row in result["growth"])}


def ledger(invoke, case, patch):
    """Entries dated D-1 / D / D+1 (amounts 1 / 10 / 100): the window [00:00Z of D, 00:00Z of D+1) counts D only, and one that
    ends at noon of D+1 also counts D+1 (``end - 1us`` still falls on D+1)."""
    from apps.payments.models_ledger_entries import LedgerEntry
    own, _ = tenants(mk_world(case))
    day = case.date
    for offset, amount in ((-1, 1), (0, 10), (1, 100)):
        fill(LedgerEntry, own.ctx, makerspace=own.space, kind="expense", domain="general", category="other_expense", method="cash",
             account="cash", amount=Decimal(amount), currency="usd", entry_date=day + timedelta(days=offset), description="r32a")

    def total(start, end):
        table = defaultdict(lambda: defaultdict(lambda: defaultdict(Decimal)))
        invoke(table, [own.space.pk], NS(start=start, end=end))
        return table["usd"][own.space.pk]["expenses"]

    def midnight(at):
        return datetime.combine(at, time.min, tzinfo=UTC)
    first = midnight(day)
    assert total(first, midnight(day + timedelta(days=1))) == 10, case.name
    assert total(first, midnight(day + timedelta(days=1)) + timedelta(hours=12)) == 110, case.name
    assert total(first, midnight(day + timedelta(days=1)) + EDGE) == 110, case.name
    assert total(None, midnight(day + timedelta(days=2))) == 111, case.name


def _case(module, name, call, makers, **options):
    operation = key(module, name)
    return operation, window_case(operation, call, makers, foreign=False, **options)


_P = "operations.reports_platform_services"
CASES = dict([
    _case("operations.reports_mobile_platform", "global_app_registrations", platform_range, ((GLOBAL_REGISTRATION, HALF_OPEN),)),
    _case("operations.reports_mobile_platform", "platform_attestation_outcomes", platform_range, ((ATTESTATION, HALF_OPEN),)),
    _case(_P, "_outcomes", outcomes, ((EMAIL, HALF_OPEN),)),
    _case(_P, "build_platform_services", platform_range, ((EMAIL, HALF_OPEN),)),
    _case("operations.reports_platform_usage", "build_platform_usage", platform_range, ((GLOBAL_REGISTRATION, HALF_OPEN), (DEVICE, HALF_OPEN))),
])
_R2 = key("operations.reports_r2_profiles", "build_platform_profile_adoption")
CASES[_R2] = column_case(_R2, adoption_call, adoption_view, (
    (handle, {"handles_claimed_in_period": HALF_OPEN, "handles_changed_in_period": HALF_OPEN}),
    (profile, {"profiles_created_in_period": HALF_OPEN})), calendar=False, foreign=False)
_INSIGHTS = key("operations.platform_insights", "platform_insights")
CASES[_INSIGHTS] = column_case(_INSIGHTS, insights_call, insights_view, ((joined, {"accounts": HALF_OPEN}),), insights_probes,
                               calendar=False, foreign=False)
_LEDGER = key("operations.platform_overview_money", "_ledger_rows")
CASES[_LEDGER] = callable_case(_LEDGER, ledger)
DATABASE_CASES = set(CASES)
