from django.core.management.base import BaseCommand, CommandError

from apps.backup.import_preflight import ImportPreflightError, validate_import_preflight
from apps.backup.release_match import made_with


class Command(BaseCommand):
    help = "Validate a host-supplied deployment archive without mutating deployment state."

    def add_arguments(self, parser):
        parser.add_argument("--encrypted-file", required=True)
        parser.add_argument("--bundle", required=True)
        parser.add_argument("--manifest", required=True)
        parser.add_argument("--continuity-secrets", required=True)
        parser.add_argument("--expected-sha256")

    def handle(self, *args, **options):
        try:
            result = validate_import_preflight(
                encrypted_file=options["encrypted_file"],
                bundle=options["bundle"],
                manifest_file=options["manifest"],
                continuity_secrets_file=options["continuity_secrets"],
                expected_sha256=options["expected_sha256"],
            )
        except ImportPreflightError as exc:
            raise CommandError(str(exc)) from exc
        release = made_with(result.manifest)
        if release:
            self.stdout.write(f"This backup was made with release {release}, the release of this server.")
        self.stdout.write("import-preflight-ok")
