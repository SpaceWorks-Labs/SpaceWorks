"""Finish what migration `card_designs/0021` could not encrypt, while people use the server.

One transaction per card: the shared encryption lock keeps a key change from retiring the key in use, and the card is
read again under a row lock, so an erased or edited card is never overwritten with what was read before.
"""
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from apps.card_designs.erasure_backfill import _was_erased
from apps.encryption.write_fence import lock_shared_pii_fences

step = import_module("apps.card_designs.migrations.0021_member_card_revoke_reason_codes")


def typed_reasons(editor):
    cards = step._rows(apps, editor, "makerspaces", "MemberCard")
    return cards.exclude(revoked_reason="").exclude(revoked_reason__in=step.REASONS)


def finish_card(editor, keys, pk, space):
    """-> True when the words are only in the activity log now."""
    lock_shared_pii_fences((space,))
    row = typed_reasons(editor).filter(pk=pk).select_for_update().values_list("revoked_reason", "revoked_note").first()
    if row is None:  # erased or finished since the list was read
        return False
    words, stored = row
    values, only_logged = {"revoked_reason": "other"}, False
    if not _was_erased("member_card", SimpleNamespace(pk=pk, makerspace_id=space)):
        keys.found.clear()  # a key may have been replaced since the last card; only failures are remembered
        try:
            note = step.joined(step.opened(keys, pk, space, stored), words)
            values["revoked_note"] = step.sealed(keys, pk, space, note)
        except Exception:
            if step._audited_reason(apps, editor, pk) != words:
                raise
            only_logged = True
    step._rows(apps, editor, "makerspaces", "MemberCard").filter(pk=pk).update(**values)
    return only_logged


class Command(BaseCommand):
    help = ("Move the typed reasons of revoked member cards that the update to 1.0.0 could not encrypt to the staff note. "
            "Safe to run again, and while the server is in use.")

    def handle(self, *args, **options):
        editor = SimpleNamespace(connection=connection)
        keys, logged = step.Keys(apps, editor), 0
        for pk, space in list(typed_reasons(editor).order_by("pk").values_list("pk", "makerspace_id")):
            try:
                with transaction.atomic():
                    logged += finish_card(editor, keys, pk, space)
            except Exception:  # noqa: BLE001 - one card never stops the rest; it is counted below
                continue
        if logged:
            self.stdout.write(f"{logged} card(s): the reason could not be encrypted. Only the activity log still has it.")
        left = len(typed_reasons(editor).values_list("pk", flat=True))
        if left:
            raise CommandError(f"{left} card(s) are left. Run the command again when the encryption key works.")
        self.stdout.write("No typed reason is left.")
