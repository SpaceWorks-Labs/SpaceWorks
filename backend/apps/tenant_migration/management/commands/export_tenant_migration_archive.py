"""Export one tenant from a short-lived process with DEK caching disabled.

Cache clearing is best-effort, not secure zeroization. The crypto boundary accepts
immutable ``bytes`` and ``WrappedDek`` is frozen, so plaintext copies cannot be wiped
in place. Running as a management command bounds their lifetime to this process.
"""

import argparse
import uuid
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.makerspaces.models import Makerspace
from apps.tenant_migration.archive_envelope import (
    MigrationArchiveError,
    build_tenant_migration_archive,
)
from apps.tenant_migration.cutover_authority import record_command_archive
from apps.tenant_migration.gate_errors import SourceMigrationGateError
from apps.tenant_migration.gate_locks import acquire_exclusive
from apps.tenant_migration.object_export import SourceMigrationObjectError
from apps.tenant_migration.organization_links import export_notice
from apps.tenant_migration.preflight import SourcePreflightError
from apps.tenant_migration.source_gate_release import release_failed_run


class Command(BaseCommand):
    help = "Build an age-encrypted source archive for one makerspace migration."

    def add_arguments(self, parser):
        parser.add_argument("--makerspace", required=True, metavar="SLUG")
        parser.add_argument("--output", required=True)
        parser.add_argument(
            "--owner-id",
            type=uuid.UUID,
            help="Stable UUID used to resume the same leased source gate.",
        )
        parser.add_argument(
            "--fencing-token",
            type=_positive_fencing_token,
            help="Current fencing token required when resuming a closed gate.",
        )

    def handle(self, *args, **options):
        try:
            makerspace = Makerspace.objects.get(slug=options["makerspace"])
        except Makerspace.DoesNotExist as exc:
            raise CommandError("Makerspace not found.") from exc
        if options.get("fencing_token") is not None and options.get("owner_id") is None:
            raise CommandError("--fencing-token requires --owner-id.")
        claimed = []
        try:
            owner_id = options.get("owner_id") or uuid.uuid4()
            self.stdout.write(f"Gate owner: {owner_id}")
            notice = export_notice(makerspace.pk)
            if notice:
                self.stdout.write(self.style.WARNING(notice))
            path, manifest, digest = build_tenant_migration_archive(
                makerspace,
                options["output"],
                gate_owner_id=owner_id,
                gate_fencing_token=options.get("fencing_token"),
                on_claim=claimed.append,
            )
            record_command_archive(makerspace, digest, manifest["source"]["gate"])
        except (
            SourcePreflightError,
            MigrationArchiveError,
            SourceMigrationGateError,
            SourceMigrationObjectError,
        ) as exc:
            self._end_freeze(claimed, options["output"])
            raise CommandError(str(exc)) from exc
        except BaseException:  # Ctrl-C too: nobody can finish this run, so its freeze must not outlive it.
            self._end_freeze(claimed, options["output"])
            raise
        self.stdout.write(self.style.SUCCESS(f"Archive: {path}"))
        self.stdout.write(f"SHA-256: {digest}")
        self.stdout.write(
            f"Fencing token: {manifest['source']['gate']['fencing_token']}"
        )

    def _end_freeze(self, claimed, output):
        """Reopen the space this run froze and drop its archive. A resumed freeze is left alone."""
        if not claimed:
            return
        Path(output).expanduser().resolve().unlink(missing_ok=True)
        with transaction.atomic():
            acquire_exclusive(claimed[0].makerspace_id)
            released = release_failed_run(claimed[0])
        if released:
            self.stderr.write("The space accepts changes again. Run the export again when you are ready.")


def _positive_fencing_token(value):
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise argparse.ArgumentTypeError("must be a positive integer") from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed
