from django.core.management.base import BaseCommand, CommandError

from apps.card_designs.erasure_backfill import clean_erased_accounts


class Command(BaseCommand):
    help = "Erase ID card details left by accounts that were deleted before 1.0.0. Safe to run again."

    def handle(self, *args, **options):
        counts = clean_erased_accounts()
        self.stdout.write(" ".join(f"{name}={value}" for name, value in counts.items()))
        if counts["failed"] or counts["skipped"]:
            raise CommandError("Some spaces could not be cleaned yet. Run the command again.")
