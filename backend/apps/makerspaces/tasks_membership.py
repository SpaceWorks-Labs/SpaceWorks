"""Beat-less-safe membership renewal sweep (registered in `run_scheduled_tasks`)."""

from celery import shared_task


@shared_task(name="apps.makerspaces.tasks_membership.run_membership_renewals_task")
def run_membership_renewals_task():
    from apps.makerspaces.membership_plan_services import run_membership_renewals

    try:
        counts = run_membership_renewals()
    except Exception:
        _run_related_sweeps()
        raise
    _run_related_sweeps()
    return counts


@shared_task(name="apps.makerspaces.tasks_membership.settle_guest_invite_task", soft_time_limit=30, time_limit=45)
def settle_guest_invite_task(invite_id):
    """Look one invited address up and create or end its pass, outside the member's request (decision 2290)."""
    from apps.makerspaces.guest_pass_sponsoring import settle_invite
    from apps.makerspaces.guards import SurfaceOff
    from apps.makerspaces.models import GuestPassInvite
    from apps.space_controls.write_policy import fanout_context
    from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from apps.tenant_rls.context import tenant_context

    counts = {"settled": 0, "skipped": 0}
    space_id = GuestPassInvite.objects.filter(pk=invite_id).values_list("makerspace_id", flat=True).first()
    if space_id is None:
        return counts
    try:
        # One space, so its own boundary; it refuses a frozen, paused or read-only space as the hourly sweep does.
        with (fanout_context("guest_invite_settle"), boundary_tenant_write(space_id),
              tenant_context(space_id, label="guest_invite_settle")):
            settle_invite(invite_id)
            counts["settled"] = 1
    except SourceMigrationGateClosed:
        counts["skipped"] = 1  # the hourly sweep settles it once the space takes writes again
    except SurfaceOff:
        pass  # guest passes went off meanwhile
    return counts


@shared_task(name="apps.makerspaces.tasks_membership.notify_waiver_published_task", soft_time_limit=600, time_limit=660)
def notify_waiver_published_task(makerspace_id, reminder_id=None):
    """Tell the active members of one space who have not accepted the current waiver."""
    from apps.makerspaces.models import MakerspaceMembership, MakerspaceWaiver
    from apps.makerspaces.notifications_p2_members import notify_member
    from apps.space_controls.write_policy import fanout_context
    from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from apps.tenant_rls.context import tenant_context

    sent = 0
    try:
        with (fanout_context("waiver_published_notice"), boundary_tenant_write(makerspace_id),
              tenant_context(makerspace_id, label="waiver_published_notice")):
            waiver = MakerspaceWaiver.objects.filter(makerspace_id=makerspace_id, is_active=True).first()
            if waiver is None:
                return {"members": 0}
            rows = MakerspaceMembership.objects.filter(
                makerspace_id=makerspace_id, status="active", user__is_active=True,
            ).exclude(accepted_waiver_id=waiver.pk).exclude(witnessed_waiver_id=waiver.pk).select_related("user", "makerspace")
            for row in rows.iterator():
                notify_member(row, "waiver_published", staff=False, reminder=reminder_id)
                sent += 1
    except SourceMigrationGateClosed:
        pass  # a frozen space sends nothing; the member area still asks for the acceptance
    return {"members": sent}


def _run_related_sweeps():
    from apps.makerspaces.guest_pass_sweeps import run_guest_pass_sweeps
    # Decision 223: guest-pass expiry and notices ride this hourly sweep (no extra beat entry), after the
    # renewal pass, each space in its own skip-and-count tenant boundary. A failure here never hides renewals.
    try:
        run_guest_pass_sweeps()
    except Exception:  # pragma: no cover - the sweep logs per space; this guards the task itself
        import logging
        logging.getLogger(__name__).exception("guest_pass_sweeps_failed")
    try:
        from apps.makerspaces.application_files_erase import run_sweep  # decision 989: abandoned and expired files
        run_sweep()
    except Exception:  # pragma: no cover - the sweep logs per file; this guards the task itself
        import logging
        logging.getLogger(__name__).exception("application_file_sweep_failed")
    try:
        from apps.makerspaces.membership_freeze_sweeps import run_freeze_resumes  # decision 980: end due pauses
        run_freeze_resumes()
    except Exception:  # pragma: no cover - per-space boundary inside; this guards the task itself
        import logging
        logging.getLogger(__name__).exception("membership_freeze_sweep_failed")
    try:
        from apps.events.join_followup import send_join_followups  # decision 223 (k): post-event join notice
        send_join_followups()
    except Exception:  # pragma: no cover - per-space boundary inside; this guards the task itself
        import logging
        logging.getLogger(__name__).exception("join_followup_sweep_failed")
    try:
        from apps.makerspaces.notifications_profile_open import send_open_notices  # decision 303d notice + backfill
        send_open_notices()
    except Exception:  # pragma: no cover - per-space boundary inside; this guards the task itself
        import logging
        logging.getLogger(__name__).exception("profile_open_notice_sweep_failed")
    try:
        from apps.member_answers.reminders import send_details_reminders  # join package: complete-your-details nudges
        send_details_reminders()
    except Exception:  # pragma: no cover - per-space boundary inside; this guards the task itself
        import logging
        logging.getLogger(__name__).exception("member_details_reminder_sweep_failed")
    try:
        from apps.operations.notice_wiring_sweeps import run_warranty_notices  # decision 976: warranty ending soon
        run_warranty_notices()
    except Exception:  # pragma: no cover - per-space boundary inside; this guards the task itself
        import logging
        logging.getLogger(__name__).exception("warranty_notice_sweep_failed")
    try:
        from apps.notifications.notice_sweeps import run_notice_announcements  # decision 980: pinned notice goes live
        run_notice_announcements()
    except Exception:  # pragma: no cover - per-space boundary inside; this guards the task itself
        import logging
        logging.getLogger(__name__).exception("notice_announce_sweep_failed")
