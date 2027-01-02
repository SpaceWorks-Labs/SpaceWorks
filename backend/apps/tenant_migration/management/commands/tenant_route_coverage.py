from django.core.management.base import BaseCommand

from apps.tenant_migration.http_tenant_coverage import tenant_write_coverage


class Command(BaseCommand):
    help = "Report tenant HTTP write concealment coverage from the active URLconf."
    # This command is also the diagnostic for the failing coverage check.
    requires_system_checks = []

    def handle(self, *args, **options):
        declared, default_concealed, unresolvable = tenant_write_coverage()
        for operation in unresolvable:
            self.stdout.write(f"{operation.method} {operation.key[0]} /{operation.route}")
        self.stdout.write(f"DECLARED={declared}")
        self.stdout.write(f"DEFAULT_CONCEALED={default_concealed}")
        self.stdout.write(f"UNRESOLVABLE={len(unresolvable)}")
        self.stdout.write(f"UNCOVERED={len(unresolvable)}")
