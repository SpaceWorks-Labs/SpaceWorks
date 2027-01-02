"""Finish a PII_MASTER_KEY rotation: move every space's data keys to the new master key.

Each key is moved in its own transaction, so the command can be stopped and run again at any
time. Output names spaces by id and keys by version only; no key material is ever printed.
"""
from collections import Counter

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.encryption.brokers.local import BinaryFernet, LocalMasterKeyBroker
from apps.encryption.models import MakerspaceEncryptionKey
from apps.encryption.services import CURRENT, PREVIOUS, UNREADABLE, rewrap_dek, wrapping_state


class Command(BaseCommand):
    help = "Re-wrap every space's data keys under the current PII_MASTER_KEY. Safe to run again."

    def add_arguments(self, parser):
        parser.add_argument("--actor-id", type=int, required=True, help="Active superadmin, for the audit log.")
        parser.add_argument("--dry-run", action="store_true", help="Report what is left; change nothing.")

    def handle(self, *args, **options):
        actor = get_user_model().objects.filter(
            pk=options["actor_id"], is_active=True, is_superuser=True).first()
        if actor is None:
            raise CommandError("--actor-id must reference an active superuser.")
        self._check_master_keys()
        if not options["dry_run"]:
            self._rewrap(actor)
        self._report(dry_run=options["dry_run"])

    @staticmethod
    def _check_master_keys():
        for name in ("PII_MASTER_KEY", "PII_MASTER_KEY_PREVIOUS"):
            value = getattr(settings, name, "")
            if not value and name == "PII_MASTER_KEY_PREVIOUS":
                continue
            try:
                BinaryFernet(value)
            except Exception:
                raise CommandError(f"{name} is missing or not a valid key. Nothing was changed.") from None

    @staticmethod
    def _keys():
        # Small rows, read before any write: an open cursor must not span the per-key transactions.
        return list(MakerspaceEncryptionKey.objects.filter(broker_backend="local").order_by("makerspace_id", "version"))

    def _rewrap(self, actor):
        broker = LocalMasterKeyBroker()
        for key in self._keys():
            if wrapping_state(key, broker) != PREVIOUS:
                continue
            try:
                rewrap_dek(key.makerspace_id, key.version, actor=actor)
            except Exception as exc:  # one key must not stop the rest; the report counts it as left
                self.stderr.write(f"space={key.makerspace_id} version={key.version} not moved "
                                  f"({type(exc).__name__}); run the command again")
            else:
                self.stdout.write(f"space={key.makerspace_id} version={key.version} moved")

    def _report(self, *, dry_run):
        """Re-read every key from the database and open it again; nothing is taken on trust."""
        broker, counts, lost = LocalMasterKeyBroker(), Counter(), 0
        for key in self._keys():
            state = wrapping_state(key, broker)
            counts[state] += 1
            if state == UNREADABLE:
                lost += key.status != MakerspaceEncryptionKey.Status.DISABLED
                self.stderr.write(f"space={key.makerspace_id} version={key.version} status={key.status} "
                                  "opens with neither master key")
        self.stdout.write(f"current={counts[CURRENT]} left={counts[PREVIOUS]} unreadable={counts[UNREADABLE]}")
        if lost:
            raise CommandError("Some keys in use open with neither master key. Keep the previous key and restore "
                               "the master key that wrapped them before you continue.")
        if counts[PREVIOUS]:
            message = "The previous master key is still needed. Do not remove PII_MASTER_KEY_PREVIOUS yet."
            if not dry_run:
                raise CommandError(message)
            self.stdout.write(message)
            return
        if counts[UNREADABLE]:
            # Only retired keys: the spaces run without them, but a kept backup may still name one.
            self.stdout.write("Only retired keys open with neither master key. The spaces work without them, but a "
                              "kept backup of a space may still need one. Set the master key that wrapped them as "
                              "PII_MASTER_KEY_PREVIOUS and run this again.")
            return
        self.stdout.write("No stored key needs the previous master key. PII_MASTER_KEY_PREVIOUS can be removed; "
                          "keep the old key in your vault until backups made before this rotation have expired.")
