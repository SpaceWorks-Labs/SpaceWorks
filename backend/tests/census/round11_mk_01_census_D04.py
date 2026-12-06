"""Round 11 lane ``mk`` shape 1 (decision 760): the platform QUOTA MONTH, ``created_at >= month_start()``.

Shape: every monthly counter reads ``datetime.now(UTC)`` and counts the rows created on or after the first
instant of the current UTC calendar month. The month is a deliberate platform unit (the module docstrings and
``policy_01`` pin "an explicit UTC offset, an instant not a local day"), so the oracle is the UTC month built
from literals in ``utc_month_start`` - NOT the space's New York calendar. For each scenario the shared builder
stores, in the persisted non-UTC ``mk_world`` tenant: a row one microsecond BEFORE the previous month's
start (never counted), one 1us before this UTC month (counted only when the clock sits in the earlier month),
one exactly AT the month start, one at the scenario instant, and the same row for another tenant (never
counted). Clock at the scenario instant: the last two count. Clock one microsecond before the month turns:
the month start moves back one month and the 1us-before-month and later rows all count.
"""
from importlib import import_module
from uuid import uuid4

from pytest import MonkeyPatch

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, freeze_module, mk_world, stamp, utc_month_start
from tests.census.scenarios_census_D04 import EDGE, key

QUOTA = "apps.managed_hosting.extra_quota_counters"


def _distinct(field):
    """A fresh value for a column inside a per-space UNIQUE constraint: a number or a random token."""
    if field.get_internal_type() == "PositiveIntegerField":
        return uuid4().int % 2_000_000_000 + 1
    return uuid4().hex[:field.max_length]


def plain(model_path, field="created_at", via_event=False, unique=(), **extra):
    """Maker for a model that carries ``makerspace`` itself (or reaches it through a required ``event``).

    ``unique`` names columns (numbers or text) inside a per-space UNIQUE constraint (card number, pickup code): the builder stores
    five rows in one space, so each row takes its own random value instead of the column's shared empty default.
    """
    module, _, name = model_path.rpartition(".")

    def make(sp, ctx, at):
        model = getattr(import_module(module), name)
        extra_values = {**extra, **{column: _distinct(model._meta.get_field(column)) for column in unique}}
        if via_event:
            from apps.events.models import Event
            row = fill(model, ctx, event=fill(Event, ctx, makerspace=sp), **extra_values)
        elif any(f.name == "makerspace" for f in model._meta.concrete_fields):
            row = fill(model, ctx, makerspace=sp, **extra_values)
        else:
            row = fill(model, ctx, **extra_values)
        return stamp(row, **{field: at})
    return make


def audited(action, meta=None):
    """Maker for counters that read the append-only audit trail: the row is recorded under the frozen clock."""
    def make(sp, ctx, at):
        from apps.audit import services
        from apps.audit.models import AuditLog
        from tests.census.round11_mk_world_census_D04 import frozen_datetime

        with MonkeyPatch.context() as local:
            local.setattr(services, "datetime", frozen_datetime(at))
            services.record(None, action, makerspace=sp, meta=meta or {})
        return AuditLog.objects.filter(makerspace=sp, action=action).order_by("-created_at").first()
    return make


def platform_email(sp, ctx, at):
    from apps.integrations.models import EmailLog
    row = fill(EmailLog, ctx, makerspace=sp, provider_source="platform", status=EmailLog.Status.SENT)
    return stamp(row, created_at=at)


# operation -> (module owning month_start, maker, call(invoke, space) -> count)
def one(maker, module=QUOTA, call=None):
    return maker, module, call or (lambda invoke, space: invoke(space))


def machine_kit(sp, ctx):
    """A machine type OWNED by ``sp`` (the built-in/global CHECK refuses an ownerless custom type) and one machine."""
    from apps.machines.models import Machine, MachineType
    tag = uuid4().hex[:8]
    kind = fill(MachineType, ctx, makerspace=sp, name="Census " + tag, slug="census-" + tag)
    return kind, fill(Machine, ctx, makerspace=sp, machine_type=kind, name="Census " + tag)


def machine_job(sp, ctx, at):
    """A service request waits in exactly one of a bucket or a queue (CHECK ``service_req_bucket_xor_queue``)."""
    from apps.machines.models import MachineServiceRequest
    from apps.machines.models_service_requests import ServiceQueue
    kind, _ = machine_kit(sp, ctx)
    queue = fill(ServiceQueue, ctx, makerspace=sp, machine_type=kind, name="Census " + uuid4().hex[:8])
    return stamp(fill(MachineServiceRequest, ctx, makerspace=sp, queue=queue), created_at=at)


def machine_session(sp, ctx, at):
    from apps.machines.models_sessions import MachineSession
    kind, machine = machine_kit(sp, ctx)
    from apps.accounts.models import User
    # CHECK ``machine_session_member_unless_device``: a session not opened by a device names its member.
    return stamp(fill(MachineSession, ctx, makerspace=sp, machine=machine, machine_type=kind, member=ctx[User]),
                 created_at=at)


def reimbursement_claim(sp, ctx, at):
    """A claim hangs off one event: its programme, request, award and claim must all name THAT event and member
    (the ``reimbursement scope mismatch`` / ``claim owner binding mismatch`` guards), so build the chain explicitly."""
    from apps.accounts.models import User
    from apps.event_reimbursements.award_models import GrantAward
    from apps.event_reimbursements.budget_models import ReimbursementBudgetPool
    from apps.event_reimbursements.claim_models import ReimbursementClaim
    from apps.event_reimbursements.config_models import ReimbursementProgramme
    from apps.event_reimbursements.request_models import GrantRequest
    from apps.events.models import Event
    event = fill(Event, ctx, makerspace=sp)
    member = User.objects.create_user(username="rc-" + uuid4().hex[:14], email=uuid4().hex[:12] + "@example.test")
    programme = fill(ReimbursementProgramme, ctx, event=event)
    request = fill(GrantRequest, ctx, programme=programme, event=event, member=member)
    pool = fill(ReimbursementBudgetPool, ctx, programme=programme)
    award = fill(GrantAward, ctx, request=request, pool=pool, amount_minor=1000)  # CHECK reimb_award_positive
    return stamp(fill(ReimbursementClaim, ctx, award=award, event=event, member=member), created_at=at)


def staff_card(sp, ctx, at):
    """``seed_world`` already issued the staff actor a card (a membership-bound row created at the REAL clock), which a
    counter frozen in the scenario month would count; push those onto 2000 so only the rows built here are in play."""
    from datetime import UTC, datetime
    from apps.card_designs.models_staff_cards import StaffCard
    StaffCard.objects.filter(makerspace=sp, membership__isnull=False).update(created_at=datetime(2000, 1, 1, tzinfo=UTC))
    return plain("apps.card_designs.models_staff_cards.StaffCard", unique=("card_number",))(sp, ctx, at)


EVENT = plain("apps.events.models.Event")
TABLE = {
    key("managed_hosting.extra_quota_counters", "member_cards_issued_monthly"): one(plain("apps.makerspaces.models.MemberCard", unique=("card_number",))),
    key("managed_hosting.extra_quota_counters", "staff_cards_issued_monthly"):
        one(staff_card),
    key("managed_hosting.extra_quota_counters", "shop_orders_monthly"): one(plain("apps.shop.models_orders.ShopOrder", unique=("pickup_code",))),
    key("managed_hosting.extra_quota_counters", "machine_jobs_monthly"):
        one(machine_job),
    key("managed_hosting.extra_quota_counters", "machine_sessions_monthly"):
        one(machine_session),
    key("managed_hosting.extra_quota_counters", "adapter_snapshots"):
        one(plain("apps.devices.models.AdapterCommand", command="snapshot")),
    key("managed_hosting.extra_quota_counters", "event_badge_prints_monthly"):
        one(plain("apps.events.models_badge_prints.EventBadgePrint", field="reported_at")),
    key("managed_hosting.extra_quota_counters", "event_registrations_monthly"):
        one(plain("apps.events.models_registration.EventRegistration", via_event=True)),
    key("managed_hosting.extra_quota_counters", "report_exports_monthly"): one(audited("report.downloaded")),
    key("managed_hosting.extra_quota_counters", "collection_sheet_rows_monthly"):
        one(audited("payment.collection_sheet_recorded", {"rows": 1})),
    key("managed_hosting.extra_quota_counters", "photo_cutout_jobs_monthly"): one(audited("card.photo_cutout_requested")),
    key("managed_hosting.extra_quota_counters_0120", "hardware_requests_monthly"):
        one(plain("apps.hardware_requests.models.HardwareRequest")),
    key("managed_hosting.extra_quota_counters_0120", "stock_transfers_monthly"):
        one(plain("apps.operations.models.StockTransfer")),
    key("managed_hosting.extra_quota_counters_0120", "stocktake_sessions_monthly"):
        one(plain("apps.operations.models.StocktakeSession", field="started_at")),
    key("managed_hosting.extra_quota_counters_0120", "shelf_checks_monthly"): one(plain("apps.devices.models.ShelfCheck")),
    key("managed_hosting.extra_quota_counters_0120", "reimbursement_claims_monthly"):
        one(reimbursement_claim),
    key("managed_hosting.space_quotas", "quota_used"):
        one(EVENT, "apps.managed_hosting.space_quotas", lambda invoke, space: invoke(space, "events_monthly")),
    key("managed_hosting.enforcement", "monthly_used"):
        one(EVENT, "apps.managed_hosting.enforcement", lambda invoke, space: invoke(space, "events_monthly")),
    key("managed_hosting.platform_limits", "platform_used"):
        one(platform_email, "apps.managed_hosting.platform_limits",
            lambda invoke, space: invoke(space, "platform_email_monthly")),
}


def builder(maker, module, call):
    def exercise(invoke, case, patch):
        world = mk_world(case)
        at = case.now
        month = utc_month_start(at)
        previous = utc_month_start(month - EDGE)
        from apps.accounts.models import User
        from apps.makerspaces.models import Makerspace
        ctx, foreign = world.ctx, {Makerspace: world.stranger.space, User: world.stranger.actor}
        maker(world.space, ctx, previous - EDGE)  # older than the previous month: never counted
        maker(world.space, ctx, month - EDGE)
        maker(world.space, ctx, month)
        maker(world.space, ctx, at)
        maker(world.stranger.space, foreign, month)  # another tenant never counts
        freeze_module(patch, import_module(module), at)
        assert call(invoke, world.space) == 2, (case.name, "clock in the month")
        freeze_module(patch, import_module(module), month - EDGE)
        assert call(invoke, world.space) == 3, (case.name, "clock one microsecond before the month turns")
        assert call(invoke, world.stranger.space) == 1, (case.name, "scoped to the tenant")
    return exercise


CASES = {operation: callable_case(operation, builder(*spec)) for operation, spec in TABLE.items()}
DATABASE_CASES = set(CASES)
