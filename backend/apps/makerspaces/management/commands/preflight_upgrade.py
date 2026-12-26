"""Run by update.sh with the new release against the old database, before the app is stopped."""

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from apps.makerspaces.migration_support.upgrade_preflight import upgrade_problems, upgrade_warnings


# Only this exit status means "the data would be refused". Any other failure says nothing about the data.
DATA_REFUSED = 3


class Command(BaseCommand):
    help = "Name the old data that the update's migrations would refuse (no writes)."
    # The database is older than the code: no check may look at tables that do not exist yet.
    requires_system_checks = []
    requires_migrations_checks = False

    def handle(self, *args, **options):
        with transaction.atomic():
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            lines = upgrade_problems(connection)
            warnings = upgrade_warnings(connection)
        if warnings:
            self.stdout.write("\n".join(warnings))
        if not lines:
            self.stdout.write("The existing data can be updated.")
            return
        self.stdout.write("\n".join(lines))
        raise CommandError("The update cannot take over this data yet.", returncode=DATA_REFUSED)
