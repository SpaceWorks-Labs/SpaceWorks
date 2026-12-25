"""Stop an import from a hand-carried file for good, and delete the unfinished space it made.

    manage.py stop_portable_import <import id> --actor-id <this server's superadmin id> \
        [--confirm <short name> --other-copy old-server|file]

Without both answers it deletes nothing and says what it would delete. ``scripts/move-space.sh stop`` runs it.
"""
import logging
import uuid

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from apps.accounts.models import User

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Stop an unfinished hand-carried import for good and delete the space it made."

    def add_arguments(self, parser):
        parser.add_argument("import_id", type=uuid.UUID)
        parser.add_argument("--actor-id", type=int, required=True)
        parser.add_argument("--confirm", default="", metavar="SHORT_NAME",
                            help="The short name of the unfinished space, typed out.")
        parser.add_argument("--other-copy", default="", choices=["old-server", "file"],
                            help="Where another copy of the space is: the old server still has it, or a file you can import.")

    def handle(self, *args, **options):
        from apps.tenant_migration.offline_stop import stop_offline_import

        actor = User.objects.filter(pk=options["actor_id"]).first()
        if actor is None:
            raise CommandError("--actor-id must name an active platform superadmin.")
        try:
            space = stop_offline_import(actor, options["import_id"], options["confirm"], options["other_copy"])
        except DatabaseError:
            logger.exception("portable_import_stop_database_error")
            raise CommandError("Not stopped (database_error): look at the log of the server, then run it again.") from None
        except Exception as exc:
            code = getattr(exc, "code", "") or type(exc).__name__
            detail = getattr(exc, "detail", None) or getattr(exc, "messages", None) or str(exc)
            raise CommandError(f"{'Not finished' if code == 'not_deleted_yet' else 'Not stopped'} ({code}): {detail}") from None
        self.stdout.write(self.style.SUCCESS(
            f"Stopped the import and deleted {space.name}. The space can be imported again."))
