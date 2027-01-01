import logging

from celery import shared_task
from django.utils import timezone

from apps.operations.report_schedule_services import run_report_schedules

logger = logging.getLogger(__name__)


@shared_task(name="apps.operations.tasks_report_schedules.run_report_schedules_task")
def run_report_schedules_task():
    from .report_delivery_mail import settle_waiting_deliveries
    from .report_export_jobs import sweep_export_jobs
    from .report_file_closed import sweep_closed_report_files
    try:
        settle_waiting_deliveries()  # before the file sweep below gives up rows that wait too long
    except Exception:
        logger.exception("report_waiting_sweep_failed")
    try:
        sweep_export_jobs(timezone.now())
    except Exception:  # a broken export job must not stop this tick's schedules
        logger.exception("report_export_sweep_failed")
    try:
        sweep_closed_report_files(timezone.now())
    except Exception:
        logger.exception("report_closed_file_sweep_failed")
    return run_report_schedules()


@shared_task(bind=True, ignore_result=True, soft_time_limit=900, time_limit=930)
def run_report_export_task(self, job_id):
    from .report_export_jobs import run_export_job
    run_export_job(job_id)
