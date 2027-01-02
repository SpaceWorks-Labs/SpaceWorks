"""Django's ``migrate``, with faster model rendering and a ``[done/total]`` counter.

The options, the signals and the migrations that run are Django's own. A run that had
migrations to apply ends with one line that says how long it took and how much memory it needed.
"""

import time

from django.core.management.commands import migrate
from django.db.models.signals import pre_migrate

from apps.operations.migrate_speed import faster_state_rendering

try:
    import resource
except ImportError:  # Windows
    resource = None


def peak_memory_mib():
    """The most memory this process has held, or None where the system does not say (Windows)."""
    if resource is None:
        return None
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024  # Linux counts in KiB


class Command(migrate.Command):
    def handle(self, *args, **options):
        self._total = self._started = 0
        began = time.monotonic()

        def count_plan(plan=None, **kwargs):
            self._total = len(plan or ())

        pre_migrate.connect(count_plan, weak=False, dispatch_uid="operations-migrate-progress")
        try:
            with faster_state_rendering():
                result = super().handle(*args, **options)
        finally:
            pre_migrate.disconnect(dispatch_uid="operations-migrate-progress")
        self.report_cost(time.monotonic() - began)
        return result

    def report_cost(self, seconds):
        if self.verbosity < 1 or not self._started:
            return
        minutes, seconds = divmod(round(seconds), 60)
        peak = peak_memory_mib()
        memory = "" if peak is None else f", peak memory {peak} MiB"
        self.stdout.write(f"Database migrations took {minutes} min {seconds} s{memory}.")

    def migration_progress_callback(self, action, migration=None, fake=False):
        if action in ("apply_start", "unapply_start") and self.verbosity >= 1 and self._total:
            self._started += 1
            self.stdout.write(f"  [{self._started}/{self._total}]", ending="")
        super().migration_progress_callback(action, migration, fake)
