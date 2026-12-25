"""Import a self-host move archive on a fresh server (release 2 L11, #128 C-23).

    manage.py import_portable_tenant_dump --archive move.tar.age --sha256 <digest> \
        --actor-id <this server's superadmin id> [--slug new-slug] [--decisions decisions.json] [--no-activate]

The archive must have been exported with THIS server's ``TENANT_MIGRATION_AGE_RECIPIENT``
as the one-shot key. It runs the ordinary admission, staging, identity-decision and
materialization pipeline; every person is created (staff keep their roles and everyone
keeps their sign-in) unless ``--decisions`` (the file ``--decisions-draft`` writes, filled in)
says otherwise. An email this server already holds refuses the import until decided.
``--decisions-draft <new file>`` imports nothing: it writes that file with one entry per person
and every choice empty, for the operator to fill in.

If the import stops after the space was created, run the same command with ``--retry <import
id>``: it finishes that import from the same archive. It never contacts the source.
"""
import logging
import uuid
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from apps.accounts.models import User
from apps.tenant_migration.import_report_lines import report_lines

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Import a PORTABLE tenant archive handed over for a self-host move, then activate the space."

    def add_arguments(self, parser):
        parser.add_argument("--archive", required=True)
        parser.add_argument("--sha256", required=True)
        parser.add_argument("--actor-id", type=int, required=True)
        parser.add_argument("--slug")
        parser.add_argument("--decisions")
        parser.add_argument("--decisions-draft", metavar="NEW_FILE",
                            help="Write a decisions file to fill in, and import nothing.")
        parser.add_argument("--no-activate", action="store_true")
        parser.add_argument("--retry", metavar="IMPORT_ID", type=uuid.UUID,
                            help="Finish the import that stopped, instead of starting a new one.")

    def handle(self, *args, **options):
        from apps.tenant_migration.import_retry import retry_import
        from apps.tenant_migration.selfhost_move_import import import_selfhost_move

        archive = Path(options["archive"])
        if not archive.is_file():
            raise CommandError("--archive must name the encrypted archive file.")
        if options["retry"] and (options["slug"] or options["decisions"]):
            raise CommandError("--retry keeps the first run's choices; leave out --slug and --decisions.")
        if options["decisions_draft"] and (
            options["retry"] or options["decisions"] or options["slug"] or options["no_activate"]
        ):
            raise CommandError("--decisions-draft imports nothing; leave out the other choices.")
        decisions = None
        if options["decisions"]:
            from apps.tenant_migration.decisions_check import read_decisions
            from apps.tenant_migration.selfhost_move_import import SelfHostImportError

            try:
                decisions = read_decisions(Path(options["decisions"]))
            except OSError:
                raise CommandError("--decisions must name a file that can be read.") from None
            except SelfHostImportError as exc:
                raise CommandError(f"Import refused ({exc.code}): {exc}") from None
        actor = User.objects.filter(pk=options["actor_id"]).first()
        if actor is None:
            raise CommandError("--actor-id must name an active platform superadmin.")
        try:
            digest, activate = options["sha256"].strip().lower(), not options["no_activate"]
            if options["decisions_draft"]:
                from apps.tenant_migration.decisions_draft import write_decisions_draft

                count, notes = write_decisions_draft(actor, archive, digest, options["decisions_draft"])
                self.stdout.write(self.style.SUCCESS(
                    f"Wrote {options['decisions_draft']} with {count} people. Nothing was imported. "
                    "Fill in every choice, then import with --decisions."))
                for note in notes:
                    self.stdout.write(note)
                return
            if options["retry"]:
                job = retry_import(actor, options["retry"], archive, digest, activate=activate)
            else:
                job = import_selfhost_move(
                    actor, archive, digest, slug=options["slug"], decisions=decisions, activate=activate,
                    announce=lambda job_id: self.stdout.write(f"Import {job_id} (keep this number for --retry)"))
        except DatabaseError:
            # Its text names columns and holds personal values: only the server log gets it.
            logger.exception("portable_tenant_import_database_error")
            raise CommandError(
                "Import refused (database_error): the database refused a row. Look at the log of the server, and run "
                "the command again; it says whether the import has to go on with --retry.") from None
        except Exception as exc:
            code = getattr(exc, "code", "") or type(exc).__name__
            detail = getattr(exc, "detail", None) or getattr(exc, "messages", None) or str(exc)
            raise CommandError(f"Import refused ({code}): {detail}") from None
        space = job.target_makerspace
        self.stdout.write(self.style.SUCCESS(f"Imported {space.name} as /{space.slug} ({space.lifecycle_state})."))
        for line in report_lines(job.materialization_report):
            self.stdout.write(line)
