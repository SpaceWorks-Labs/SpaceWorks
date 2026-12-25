"""Scheduled expiry and FIFO promotion; G registers source-gated task entry points."""
from contextlib import ExitStack, contextmanager
from datetime import timedelta
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext
from apps.audit.models import AuditLog
from apps.core.lock_order import lock_makerspace_rows
from apps.events.contracts.providers import LockedContext
from apps.events.models import Event
from apps.tenant_migration.gate_runtime import boundary_tenant_write
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from .admission_errors import fail
from .admission_models import HackathonApplication, HackathonConfig
from .admission_ports import ports
from .admission_transactions import CommandContext, admission_enabled, lock_accounts, lock_domain_parents, notice, record
from .capacity_admission import occupancy


@contextmanager
def maintenance_boundary(event_id):
    """Internal task only. No client flag or actor can request this authority."""
    from apps.events.services_capabilities import admit_capabilities

    def revalidate(fresh):
        if not admission_enabled(fresh.makerspace):
            fail("not_found", gettext("Not found."), status=404)

    integration = ports()
    event = get_object_or_404(Event, pk=event_id)
    tenants, accounts = integration.event_scopes(event_id=event_id, account_ids=())
    tenants, accounts = tuple(sorted(set(tenants))), tuple(sorted(set(accounts)))
    integration.assert_encryption_ready(event_id=event_id)
    with ExitStack() as stack:
        for tenant_id in tenants:
            stack.enter_context(boundary_tenant_write(tenant_id))
        stack.enter_context(transaction.atomic())
        stack.enter_context(integration.fences(tenant_ids=tenants, account_ids=accounts))
        roles = {pk: "write" if pk == event.makerspace_id else "lock_only" for pk in tenants}
        list(lock_makerspace_rows(tenants, role=roles, pii_tenants=()))
        event = integration.lock_event(event_id=event_id, account_ids=accounts)
        admit_capabilities(
            event, "hackathons.admission_maintenance.maintenance_boundary", revalidate=revalidate,
        )
        lock_accounts(integration, event, accounts)
        config = get_object_or_404(HackathonConfig.objects.select_for_update(), event=event)
        lock_domain_parents(event_id)
        yield CommandContext(event, config, None,
            LockedContext(event_id=event_id, tenant_ids=tenants, account_ids=accounts), None, None)


def expire_due(*, event_id, limit=100, keep_missed=False):
    """Idempotent by current state/deadline; bounded batches, no external I/O."""
    from .admission_rsvp import subject_applications_locked, end_group_locked
    expired = 0
    with maintenance_boundary(event_id) as ctx:
        lapsed = HackathonApplication.objects.filter(event=ctx.event, state="offered", rsvp_due_at__lte=timezone.now())
        if keep_missed:  # their renewal failed, so they wait for it (decision 2316) while newer ones expire
            lapsed = lapsed.filter(rsvp_due_at__gt=timezone.now() - MISSED_AFTER)
        due = list(lapsed.order_by("rsvp_due_at", "pk")[:limit])
        handled = set()
        # A first sweep meets offers of events long over: they are closed without telling anyone.
        over = ctx.event.status == "completed" or timezone.now() >= ctx.event.ends_at
        for app in due:
            if app.pk in handled:
                continue
            cohort, applications = subject_applications_locked(app)
            if not cohort:
                app = HackathonApplication.objects.select_for_update().get(pk=app.pk)
                applications = [app]
            if any(a.state != "offered" for a in applications):
                continue
            end_group_locked(ctx, applications, "expired", reason_code="rsvp_deadline", quiet=over)
            handled.update(a.pk for a in applications)
            expired += len(applications)
            if cohort:
                cohort.state, cohort.version = "expired", cohort.version + 1
                cohort.save()
        from .admission_promotion import promote_after_release
        promote_after_release(ctx)
    return expired


# The sweep runs every few minutes, so an offer this far past its deadline was never swept.
MISSED_AFTER = timedelta(hours=1)
FRESH_PERIOD = timedelta(hours=48)


def _renewed_before(ctx, app):
    rows = AuditLog.objects.filter(makerspace=ctx.event.makerspace, action="event.hackathon.rsvp_extended",
        target_type=app._meta.label_lower, target_id=str(app.pk), meta__reason_code="sweep_missed")
    return (rows.filter(created_at__gte=app.offered_at) if app.offered_at else rows).exists()


def _return_frozen_time(ctx):
    """A cancelled move gives an offer that was running the time the freeze took, once, up to the event's start.

    A backup's short freeze gives nothing back.
    """
    from .admission_rsvp import subject_applications_locked
    reopened = SourceMigrationGate.objects.filter(makerspace=ctx.event.makerspace, state="open",
        reopened_at__isnull=False).values_list("reopened_at", flat=True).first()
    if not reopened:
        return
    closed = AuditLog.objects.filter(makerspace=ctx.event.makerspace, action="tenant_migration.source_gate_closed",
        created_at__lte=reopened).order_by("-created_at").values_list("created_at", "meta").first()
    if not closed or closed[1].get("purpose") != "migration":
        return
    running = list(HackathonApplication.objects.filter(event=ctx.event, state="offered",
        offered_at__lte=closed[0], rsvp_due_at__gt=closed[0]).order_by("rsvp_due_at", "pk"))
    done = set()
    for app in running:
        if app.pk in done:
            continue
        cohort, applications = subject_applications_locked(app)
        if not cohort:
            applications = [HackathonApplication.objects.select_for_update().get(pk=app.pk)]
        if any(a.state != "offered" for a in applications):
            continue
        for item in applications:
            done.add(item.pk)
            deadline = min(item.rsvp_due_at + (reopened - closed[0]), ctx.event.starts_at)
            if deadline <= item.rsvp_due_at or AuditLog.objects.filter(makerspace=ctx.event.makerspace,
                    action="event.hackathon.rsvp_extended", target_type=item._meta.label_lower,
                    target_id=str(item.pk), meta__reason_code="move_cancelled", created_at__gte=reopened).exists():
                continue
            item.rsvp_due_at, item.version = deadline, item.version + 1
            item.save()
            record(ctx, "rsvp_extended", item, reason_code="move_cancelled", version=item.version)
            notice(ctx, item, "rsvp_extended")


def renew_missed_offers(*, event_id):
    """Decision 2316: an offer that ran out while nothing swept gets a fresh short period and a notice.

    Once per offer, and never past the event's start: after that the ordinary expiry closes it.
    """
    from .admission_rsvp import subject_applications_locked
    with maintenance_boundary(event_id) as ctx:
        _return_frozen_time(ctx)  # first: a returned offer is not a missed one
        now = timezone.now()
        deadline = min(now + FRESH_PERIOD, ctx.event.starts_at)
        if ctx.event.status != "published" or deadline <= now:
            return 0
        # No limit: an offer left for a later run would be expired by this one.
        missed = list(HackathonApplication.objects.filter(event=ctx.event, state="offered",
            rsvp_due_at__lte=now - MISSED_AFTER).order_by("rsvp_due_at", "pk"))
        renewed = set()
        for app in missed:
            if app.pk in renewed:
                continue
            cohort, applications = subject_applications_locked(app)
            if not cohort:
                applications = [HackathonApplication.objects.select_for_update().get(pk=app.pk)]
            if any(a.state != "offered" for a in applications) or any(_renewed_before(ctx, a) for a in applications):
                continue
            for item in applications:
                item.rsvp_due_at, item.version = deadline, item.version + 1
                item.save()
                record(ctx, "rsvp_extended", item, reason_code="sweep_missed", version=item.version)
                notice(ctx, item, "rsvp_extended")
                renewed.add(item.pk)
        return len(renewed)


def promotion_preview(*, event, config):
    from .admission_promotion import waitlist_in_order
    from .capacity_admission import preview

    groups, seen = [], set()
    for app in waitlist_in_order(event):
        key = ("cohort", app.cohort_id) if app.cohort_id else ("application", app.pk)
        if key in seen:
            continue
        seen.add(key)
        count = app.cohort.applications.count() if app.cohort_id else 1
        groups.append((key, count))
    return preview(event, config, groups)


def promote_waiters(*, event_id, actor, data):
    """Staff explicit FIFO release uses the same decision service and N reviews.

    A group that cannot be offered now is skipped and recorded, as automatic promotion does.
    """
    from .admission_transactions import command
    from .admission_promotion import offer_group_locked, skipped_group_locked, waiting_groups, waitlist_in_order
    from .review_models import ApplicationDecisionBatch
    from .admission_errors import check_version
    with command(event_id=event_id, actor=actor, data=data, action="waitlist.promote", permission="review_applications", capability_command="hackathons.admission_maintenance.promote_waiters") as ctx:
        if ctx.reference:
            return get_object_or_404(ApplicationDecisionBatch, pk=ctx.reference["id"], event=ctx.event)
        check_version(ctx.config, data["expected_version"])
        batch = ApplicationDecisionBatch.objects.create(event=ctx.event, actor=actor)
        offered = skipped = 0
        for app, subject, people in waiting_groups(list(waitlist_in_order(ctx.event))):
            reason = offer_group_locked(ctx, app, subject, people, reason_code="waitlist_fifo", batch=batch)
            if reason:
                skipped_group_locked(ctx, app, people, reason)
                skipped += 1
            else:
                offered += 1
        batch.state, batch.committed_at = "committed", timezone.now()
        batch.save()
        record(ctx, "waitlist_promoted", batch, count=offered, skipped=skipped)
        ctx.finish("decision_batch", batch.pk)
        return batch


def resume_waitlist(*, event_id):
    """G's periodic sweep resumes the persisted cursor after queue/task loss."""
    from .admission_promotion import promote_locked
    with maintenance_boundary(event_id) as ctx:
        return promote_locked(ctx, restart=False)


def freeze_closed_applications(*, event_id, limit=100):
    """Lock the as-of date at application close without approving or clearing review."""
    from .admission_answers import lock_answers_locked
    with maintenance_boundary(event_id) as ctx:
        if not ctx.config.application_closes_at or timezone.now() < ctx.config.application_closes_at:
            return 0
        applications = list(HackathonApplication.objects.select_for_update().filter(event=ctx.event,
            state="submitted", answer_locked_at__isnull=True).order_by("pk")[:max(1, min(limit, 200))])
        for app in applications:
            lock_answers_locked(ctx, app, closing=True)
            app.version += 1
            app.save(update_fields=["version"])
        return len(applications)
