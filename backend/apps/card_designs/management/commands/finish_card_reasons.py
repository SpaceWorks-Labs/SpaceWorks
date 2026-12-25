from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = ("Move the typed reasons of revoked member cards that the update to 1.0.0 could not encrypt to the staff note. "
            "Safe to run again.")

    def handle(self, *args, **options):
        step = import_module("apps.card_designs.migrations.0021_member_card_revoke_reason_codes")
        kept = step.close_reasons(apps, SimpleNamespace(connection=connection))
        if kept:
            raise CommandError(f"{kept} card(s) are left. Run the command again when the encryption key works.")
        self.stdout.write("No typed reason is left.")
