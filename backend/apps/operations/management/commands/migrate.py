"""Django's ``migrate``, with faster model rendering and a ``[done/total]`` counter.

The options, the signals and the migrations that run are Django's own.
"""

from django.core.management.commands import migrate
from django.db.models.signals import pre_migrate

from apps.operations.migrate_speed import faster_state_rendering


class Command(migrate.Command):
    def handle(self, *args, **options):
        self._total = self._started = 0

        def count_plan(plan=None, **kwargs):
            self._total = len(plan or ())

        pre_migrate.connect(count_plan, weak=False, dispatch_uid="operations-migrate-progress")
        try:
            with faster_state_rendering():
                return super().handle(*args, **options)
        finally:
            pre_migrate.disconnect(dispatch_uid="operations-migrate-progress")

    def migration_progress_callback(self, action, migration=None, fake=False):
        if action in ("apply_start", "unapply_start") and self.verbosity >= 1 and self._total:
            self._started += 1
            self.stdout.write(f"  [{self._started}/{self._total}]", ending="")
        super().migration_progress_callback(action, migration, fake)
