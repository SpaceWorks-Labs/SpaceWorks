from celery import shared_task
from django.utils import timezone

from apps.operations.report_schedule_services import run_report_schedules


@shared_task(name="apps.operations.tasks_report_schedules.run_report_schedules_task")
def run_report_schedules_task():
    from .report_export_jobs import sweep_export_jobs
    sweep_export_jobs(timezone.now())
    return run_report_schedules()


@shared_task(bind=True, ignore_result=True, soft_time_limit=900, time_limit=930)
def run_report_export_task(self, job_id):
    from .report_export_jobs import run_export_job
    run_export_job(job_id)
