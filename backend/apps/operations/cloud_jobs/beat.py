"""Managed full beat adapter using the DB journal for restart due timestamps.

I selects this scheduler only for the managed full profile. Host beat keeps its
persistent --schedule file and existing clock-slot semantics.
"""
import time

from celery.beat import Scheduler
from celery.schedules import maybe_schedule
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.utils import timezone

from .catalog import periodic_catalog
from .full_scheduler import leader


class DatabaseScheduler(Scheduler):
    max_interval = 60

    def setup_schedule(self):
        if (getattr(settings, "SPACEWORKS_DEPLOYMENT_MODE", "host") != "managed"
                or getattr(settings, "SPACEWORKS_DEPLOYMENT_PROFILE", "full") == "free"):
            raise ImproperlyConfigured("DatabaseScheduler requires the managed full profile")
        self.max_interval = 60
        # The journal, not a shelve file, is the managed schedule authority.
        self._leader_context = None
        self._leader = None

    def tick(self, **kwargs):
        from apps.operations.models_cloud_jobs import CloudTaskState
        from apps.operations.models_scheduling import PeriodicTaskRun
        from .diagnostics import scheduler_heartbeat
        if self._leader_context is None:
            context = leader()
            lock = context.__enter__()
            self._leader_context, self._leader = context, lock
        self._leader.check()
        scheduler_heartbeat("beat")
        now = timezone.now()
        retries = {state.key: state for state in CloudTaskState.objects.filter(status="failed", next_due_at__lte=now)}
        dispatch_error = None  # the first failure; later tasks still get this tick
        for task in periodic_catalog():
            self._leader.check()
            with transaction.atomic():
                row, _ = PeriodicTaskRun.objects.select_for_update().get_or_create(
                    name=task.key, defaults={"last_run_at": now})
                declaration = settings.CELERY_BEAT_SCHEDULE.get(task.key, {})
                schedule = maybe_schedule(declaration.get("schedule", task.minutes * 60), app=self.app)
                retry = retries.get(task.key)
                retry_due = retry is not None and (row.last_run_at is None or row.last_run_at <= retry.last_attempt_at)
                if not retry_due and not schedule.is_due(row.last_run_at or now).is_due:
                    continue
                try:
                    self._leader.check()
                    task.resolve().apply_async()
                except Exception as exc:
                    row.last_error = "DispatchFailure"
                    row.save(update_fields=["last_error"])
                    dispatch_error = dispatch_error or exc
                else:
                    row.last_run_at, row.last_error = now, ""
                    row.save(update_fields=["last_run_at", "last_error"])
        if dispatch_error is not None:
            raise dispatch_error
        return self.max_interval

    def sync(self):
        pass  # Each due claim is already committed in PostgreSQL.

    def close(self):
        if self._leader_context is not None:
            self._leader_context.__exit__(None, None, None)
            self._leader_context, self._leader = None, None


def run_loop(command, *, lane, interval=60, stop=None):
    """No swallowed failures or threads. Entrypoint/host writer admission is M/I's."""
    if lane not in {"scheduler", "worker"} or not 1 <= interval <= 60:
        raise ValueError("A separate scheduler/worker lane and interval 1..60 are required")
    with leader(lane) as lock:
        while stop is None or not stop():
            if lock is not None:
                lock.check()
            command(lock)
            time.sleep(interval)
