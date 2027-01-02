from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.audit.action_reference import DOCUMENT_PATH, render


class Command(BaseCommand):
    help = "Render docs/audit-action-reference.md from the audit presentation catalogue."

    def add_arguments(self, parser):
        parser.add_argument("--output", help="File to write (default: the repository's docs/audit-action-reference.md).")
        parser.add_argument("--print", dest="print_document", action="store_true", help="Print the document instead of writing it.")

    def handle(self, *args, **options):
        document = render()
        if options["print_document"]:
            self.stdout.write(document, ending="")
            return
        target = Path(options["output"] or Path(settings.BASE_DIR).parent.joinpath(*DOCUMENT_PATH))
        target.write_bytes(document.encode("utf-8"))
        self.stdout.write(f"Wrote {target}")
