"""Finance creates policy and its initial fund atomically; PATCH never upserts."""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone
from apps.makerspaces.local_time import add_local_days
from apps.events.programme.commands import fingerprint
from apps.payments.currencies import normalize_supported_currency
from apps.payments.event_payouts.errors import require
from apps.payments.event_payouts.validation import minor
from .config_models import ReimbursementProgramme
from .budget_models import ReimbursementBudgetPool
from .budget_service import fund_locked
from .transactions import command, changed
from .policy import POLICY_FIELDS, validate_policy


PROJECT_POLICY_FIELDS = ("required_submission", "required_submission_stage", "require_project_submission")


def _validate_settings(current, updates, event):
    candidate = {**current, **updates}
    if "require_project_submission" in updates and "required_submission" not in updates:
        # Legacy clients submit only the yes/no switch. Let validation derive the rule.
        candidate.pop("required_submission", None)
        candidate.pop("required_submission_stage", None)
    return validate_policy(candidate, event=event)


def create_or_get(*, request, event_id, data):
    currency = normalize_supported_currency(data["currency"])
    minor(data["initial_total_minor"], zero=True)
    with command(event_id=event_id, actor=request.user, request=request, data=data,
                 action="programme.initialize", finance=True) as ctx:
        if ctx.replay:
            return ctx.replay
        require(data["expected_version"] == 0, "stale_version")
        defaults = {name: ReimbursementProgramme._meta.get_field(name).get_default() for name in POLICY_FIELDS}
        defaults["claim_due_at"] = add_local_days(ctx.event.makerspace, ctx.event.ends_at, 30)
        settings = _validate_settings(defaults, data["initial_settings"], ctx.event)
        require(settings["enabled"] is False, "programme_must_start_disabled", status=400)
        initialization_digest = fingerprint({"currency": currency, "initial_total_minor": data["initial_total_minor"],
                                             "initial_settings": settings})
        existing = ReimbursementProgramme.objects.select_for_update().filter(event=ctx.event).first()
        if existing:
            require(existing.initialization_digest == initialization_digest, "programme_initialization_conflict")
            pool = ReimbursementBudgetPool.objects.get(programme=existing, currency=existing.currency, audience="participants")
            return ctx.finish(existing, created=False, pool_id=pool.pk, pool_version=pool.version)
        require("claim_due_at" in settings, "claim_due_at_required", status=400)
        row = ReimbursementProgramme.objects.create(event=ctx.event, currency=currency, created_by=ctx.actor,
            approved_by=ctx.actor, initialization_operation_id=data["operation_id"],
            initialization_digest=initialization_digest, **settings)
        pool = ReimbursementBudgetPool.objects.create(programme=row, currency=currency)
        fund_locked(pool, data["initial_total_minor"], operation_id=data["operation_id"], actor=ctx.actor,
                    reason_code="initial_funding")
        # Creation's initial funding is part of version one, not a later edit.
        pool.version = 1
        pool.save(update_fields=["version"])
        ctx.audit("event.reimbursement.programme_initialized", row, pool_id=pool.pk)
        return ctx.finish(row, created=True, pool_id=pool.pk, pool_version=pool.version)


def configure(*, request, event_id, data):
    minor(data["budget_delta_minor"], signed=True)
    with command(event_id=event_id, actor=request.user, request=request, data=data,
                 action="programme.configure", finance=True) as ctx:
        if ctx.replay:
            return ctx.replay
        row = ReimbursementProgramme.objects.select_for_update().filter(event=ctx.event).first()
        require(row is not None, "programme_not_initialized")
        pool = ReimbursementBudgetPool.objects.select_for_update().get(pk=data["pool_id"], programme=row)
        ctx.cas(row)
        require(pool.version == data["expected_pool_version"] and row.finance_policy_revision == data["policy_revision"], "stale_version")
        combined = {name: getattr(row, name) for name in POLICY_FIELDS}
        updates = data["settings"]
        normalized = _validate_settings(combined, updates, ctx.event)
        settings = {key: normalized[key] for key in updates}
        if updates.keys() & set(PROJECT_POLICY_FIELDS):
            settings.update({key: normalized[key] for key in PROJECT_POLICY_FIELDS})
        if row.imported_paused:
            require(data.get("reconciliation_confirmed") is True, "finance_reconciliation_required")
            from django.db.models import Sum
            totals = pool.reservations.aggregate(held=Sum("held_minor"), committed=Sum("committed_minor"))
            require((totals["held"] or 0, totals["committed"] or 0) == (pool.reserved_minor, pool.committed_minor),
                    "budget_reconciliation_required")
        fund_locked(pool, data["budget_delta_minor"], operation_id=data["operation_id"], actor=ctx.actor,
                    reason_code=data["reason_code"])
        now = timezone.now()
        enabled = settings.get("enabled", row.enabled)
        was_running = row.enabled and not row.imported_paused
        if enabled and row.clock_paused_at is not None:
            _resume_claim_clock(row, space=ctx.event.makerspace, actor=ctx.actor, now=now)
        elif was_running and not enabled:
            settings["clock_paused_at"] = row.clock_paused_at or now
        changed(row, **settings, imported_paused=False, finance_policy_revision=row.finance_policy_revision + 1)
        ctx.audit("event.reimbursement.programme_configured", row, pool_id=pool.pk, policy_revision=row.finance_policy_revision)
        if data["budget_delta_minor"] > 0:
            from .notices import reviewer_preview_locked
            reviewer_preview_locked(ctx, pool)
        return ctx.finish(row, pool_id=pool.pk, pool_version=pool.version)


def _resume_award_clock(programme, *, duration):
    """Give back the paused time to offers awaiting an answer and to accepted awards with no claim yet.

    An offer still has to be answered before the event ends. Returns the awards moved, for the audit entry."""
    from .accepted_policy import claim_due
    from .award_models import GrantAward
    from .work_items import schedule_award_locked

    awards = GrantAward.objects.select_for_update(of=("self",)).select_related("request__event").filter(
        request__programme=programme, state__in=("offered", "accepted"), claim__isnull=True).order_by("pk")
    moved = []
    for award in awards.iterator(chunk_size=100):
        award.claim_due_at = claim_due(award, programme) + duration
        award.due_revision += 1
        fields = ["claim_due_at", "due_revision", "version"]
        if award.state == "offered":
            latest = award.request.event.ends_at - timedelta(microseconds=1)
            award.accept_by = max(award.accept_by, min(award.accept_by + duration, latest))
            fields.append("accept_by")
        award.version += 1
        # A plain save, as the claim path does: a module switch holds no events admission, which `changed` demands.
        award.save(update_fields=fields)
        schedule_award_locked(award)
        moved.append(award.pk)
    return moved


def _resume_claim_clock(programme, *, space, actor, now):
    from apps.audit.services import record
    from .claim_models import ReimbursementClaim
    from .work_items import schedule_claim_locked

    duration = now - programme.clock_paused_at
    paused_seconds = str(Decimal(duration // timedelta(microseconds=1)).scaleb(-6))
    award_ids = _resume_award_clock(programme, duration=duration)
    fields = ("effective_due_at", "info_due_at", "appeal_due_at")
    claims = ReimbursementClaim.objects.select_for_update().filter(
        event_id=programme.event_id, domain_closed_at__isnull=True,
        state__in=("draft", "open", "returned_for_info", "submitted", "under_review", "partially_approved", "rejected"),
    ).order_by("pk")
    for claim in claims.iterator(chunk_size=100):
        for field in fields:
            value = getattr(claim, field)
            if value is not None:
                setattr(claim, field, value + duration)
        claim.version += 1
        claim.due_revision += 1
        claim.save(update_fields=[*fields, "version", "due_revision"])
        schedule_claim_locked(claim)
        record(actor, "event.reimbursement.claim_deadline_resumed", makerspace=space, target=claim,
               meta={"paused_seconds": paused_seconds, "due_revision": claim.due_revision})
    record(actor, "event.reimbursement.claim_clock_resumed", makerspace=space, target=programme,
           meta={"paused_at": programme.clock_paused_at.isoformat(), "paused_seconds": paused_seconds,
                 "award_ids": award_ids})
    programme.clock_paused_at = None
    programme.save(update_fields=["clock_paused_at"])


def module_clock_changed(space, *, enabled, actor):
    """Module installation already holds this makerspace lock."""
    from apps.audit.services import record
    from apps.core.lock_order import lock_domain_parent
    from apps.events.models import Event, EventSeries

    now = timezone.now()
    programmes = ReimbursementProgramme.objects.filter(event__makerspace=space, enabled=True, imported_paused=False)
    events = Event.objects.filter(pk__in=programmes.values("event_id"))
    series = EventSeries.objects.filter(pk__in=events.values("series_id"))
    list(lock_domain_parent((space.pk,), series, role="write").values_list("pk", flat=True))
    event_ids = list(lock_domain_parent((space.pk,), events, role="write").values_list("pk", flat=True))
    programmes = programmes.filter(event_id__in=event_ids).select_for_update(of=("self",)).order_by("pk")
    for programme in programmes.iterator(chunk_size=100):
        if enabled and programme.clock_paused_at is not None:
            _resume_claim_clock(programme, space=space, actor=actor, now=now)
        elif not enabled and programme.clock_paused_at is None:
            programme.clock_paused_at = now
            programme.save(update_fields=["clock_paused_at"])
            record(actor, "event.reimbursement.claim_clock_paused", makerspace=space, target=programme)

