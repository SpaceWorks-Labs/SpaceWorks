from django.core.management.base import BaseCommand, CommandError

from apps.tenant_migration.tenant_dump_database_cleanup import sweep_stale_databases
from apps.tenant_migration.tenant_dump_staging import sweep_stale_staging


class Command(BaseCommand):
    help = "Remove expired, owned tenant dump staging directories and scratch databases."

    def handle(self, *args, **options):
        failures = []
        for sweep in (sweep_stale_staging, sweep_stale_databases):
            try:
                self.stdout.write(f"{sweep.__name__}: {sweep()}")
            except Exception as exc:
                failures.append(f"{sweep.__name__}: {type(exc).__name__}")
        if failures:
            raise CommandError(", ".join(failures))
