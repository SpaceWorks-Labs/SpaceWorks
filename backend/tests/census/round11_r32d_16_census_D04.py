"""Round 32 lane D shard 16 (decisions 627, 760, 898, 1016): Beat references of clock-free orchestrator tasks whose temporal decisions live in registered proofs.

Same ``credited`` shape as ``round11_r30_05_census_D04`` (re-checked from the CURRENT source on every run): the Beat name resolves to exactly the task function, the function is a task whose body names no clock,
every listed TARGET is a registered proof (``registry.CASES``) or a re-derived non-temporal exemption AND is still named in the body, and every listed NON-TIME callee is not a census operation. Credit is lent only
by targets, never by the orchestrator (FIX-756).

Beat rows whose own function row is another lane's open row (``operations.tasks.finalize_report_rollups_task``, ``event_reimbursements.tasks.sweep_deadlines_task``, ``payments.event_payouts.tasks``) are credited
by the family mechanism once that lane registers the function, so they are deliberately absent here.
"""
from tests.census.round11_r30_05_census_D04 import credited
from tests.census.round11_r37_01_census_D04 import dead_window


def dead_destinations(scenario, patch):
    """``credited`` structure (``disable`` is not a census operation) plus the real ``dead`` boundary proof (decision 1046): ``dead`` is a stored-instant comparison the scanner cannot see."""
    credited("apps.integrations.destination_health.disable_dead_destinations_task", (), (("apps.integrations.destination_health", "disable"),),
             proved=(("apps.integrations.destination_health", "dead"),))(scenario, patch)
    dead_window(scenario, patch)


def wallet_refresh(scenario, patch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from apps.card_designs.tasks import refresh_wallet_passes
    from apps.card_designs.wallet import service
    from apps.operations.cloud_jobs import bounded

    credited(
        "apps.card_designs.tasks.refresh_wallet_passes", ("card_designs.wallet.service:sweep_changed",),
        (("apps.operations.cloud_jobs.bounded", "rows"),),
    )(scenario, patch)
    sweep = Mock(return_value=2)
    patch.setattr(service, "sweep_changed", sweep)
    assert refresh_wallet_passes.run(limit=23) == 2
    sweep.assert_called_once_with(limit=23)
    sweep.reset_mock()
    with bounded.scope(SimpleNamespace(checkpoint={}, limit=7)):
        assert refresh_wallet_passes.run(limit=23) == 2
    sweep.assert_called_once_with(limit=7)


_M = "apps.makerspaces."
CASES = {
    "beat::apps.card_designs.tasks.remind_photo_requests": credited("apps.card_designs.tasks.remind_photo_requests", ("card_designs.photos:send_due_reminders",)),
    "beat::apps.card_designs.tasks.refresh_wallet_passes": wallet_refresh,
    "beat::apps.integrations.tasks_messaging_settings.wipe_messaging_credentials_task": credited(
        "apps.integrations.tasks_messaging_settings.wipe_messaging_credentials_task", ("integrations.messaging.senders:wipe_retired_credentials",)),
    "beat::apps.operations.tasks_platform.run_platform_problem_checks_task": credited(
        "apps.operations.tasks_platform.run_platform_problem_checks_task", ("operations.platform_problems:run_problem_checks",)),
    "beat::apps.integrations.destination_health.disable_dead_destinations_task": dead_destinations,
    "beat::apps.makerspaces.tasks.refresh_github_contributions_task": credited(
        "apps.makerspaces.tasks.refresh_github_contributions_task", ("makerspaces.github_contributions:due_for_sync", "makerspaces.github_contributions:refresh")),
    "beat::apps.makerspaces.tasks_membership.run_membership_renewals_task": credited(
        "apps.makerspaces.tasks_membership.run_membership_renewals_task",
        ("makerspaces.guest_pass_sweeps:run_guest_pass_sweeps", "makerspaces.application_files_erase:run_sweep", "events.join_followup:send_join_followups",
         "makerspaces.membership_renewals:run_membership_renewals", "makerspaces.membership_freeze_sweeps:run_freeze_resumes",
         "member_answers.reminders:send_details_reminders", "operations.notice_wiring_sweeps:run_warranty_notices", "notifications.notice_sweeps:run_notice_announcements"), helpers=("_run_related_sweeps",)),
    "beat::apps.payments.donations.tasks.raise_pledges_task": credited(
        "apps.payments.donations.tasks.raise_pledges_task", ("payments.donations.tasks:_local_candidates", "payments.donations.pledges:due_pledge_ids"),
        (("apps.payments.donations.pledges", "raise_one"),), today=True),
    "beat::apps.payments.donations.tasks.remind_perks_task": credited(
        "apps.payments.donations.tasks.remind_perks_task", ("payments.donations.tasks:_local_candidates", "payments.donations.tasks:due_perk_ids"),
        (("apps.payments.donations.tasks", "remind_perk"),), today=True),
}
DATABASE_CASES = {"beat::apps.integrations.destination_health.disable_dead_destinations_task"}
