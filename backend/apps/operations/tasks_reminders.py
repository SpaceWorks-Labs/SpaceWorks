from celery import shared_task

from apps.operations.reminder_sweeper import run_reminder_sweep


@shared_task(name="apps.operations.tasks_reminders.run_reminder_sweep_task")
def run_reminder_sweep_task():
    from apps.integrations.broadcasts_worker import resume_broadcasts
    resume_broadcasts()
    from apps.separability.registry import runtime_active
    if runtime_active("maintenance"):
        from apps.maintenance.repairs.dispatch_sweep import fail_unsent_messages
        fail_unsent_messages()
    return run_reminder_sweep()
