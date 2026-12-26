from django.core.management.base import BaseCommand

from apps.hardware_requests.services_return_reminders import run_return_reminders
from apps.operations.sweep_isolation import fails_once


class Command(BaseCommand):
    help = "Send due return reminder emails for active hardware requests."

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit",
            type=int,
            default=200,
            help="Selection cap globally for legacy reminders and per makerspace and source for the reminder ladder.",
        )

    def handle(self, *args, **options):
        with fails_once():
            result = run_return_reminders(limit=options["limit"])
        self.stdout.write(
            self.style.SUCCESS(
                f"Return reminders sent: {result['sent']}; skipped: {result['skipped']}"
            )
        )
