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
