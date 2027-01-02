"""Encrypt fixed scoped PII and synchronize H3 search artifacts atomically."""

from django.apps import apps
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from contextlib import ExitStack
from uuid import UUID

from apps.encryption.append_only import APPEND_ONLY_LABELS, NotReadableAgain, encrypt_append_only
from apps.encryption.crypto import PiiUnavailable, is_envelope
from apps.encryption.look_alikes import key_history
from apps.encryption.registry import fields_for_label, registered_labels
from apps.encryption.maintenance_programme import IMMUTABLE_LABELS, MANDATORY_SOURCE_LABEL, encrypt_immutable
from apps.encryption.write_fence import assert_mapped_write_allowed, fence_operation


FILTERS = {
    label: {fields_for_label(label)[0].makerspace_path.replace(".", "__"): None}
    for label in registered_labels()
}


class Command(BaseCommand):
    help = "Backfill authenticated scoped PII and its generation-bound indexes."

    def add_arguments(self, parser):
        parser.add_argument("--makerspace", type=int, required=True)
        parser.add_argument("--model", choices=sorted(registered_labels()), required=True)
        parser.add_argument("--batch-size", type=int, default=100)
        parser.add_argument("--resume-after-pk", type=int, default=0)
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--verify-only", action="store_true")
        parser.add_argument("--fence-operation", type=UUID)

    def handle(self, *args, **options):
        if options["batch_size"] < 1:
            raise CommandError("--batch-size must be positive")
        mutate = not options["dry_run"] and not options["verify_only"]
        if mutate and not settings.PII_ENCRYPTION_ENABLED:
            raise CommandError("PII_ENCRYPTION_ENABLED must be enabled before backfill.")
        label, makerspace_id = options["model"], options["makerspace"]
        if mutate and any(field.encryption_required for field in fields_for_label(label)):
            raise CommandError("Mandatory finance fields are encrypted on insertion. Use --verify-only; plaintext repair is forbidden.")
        model = apps.get_model(label)
        filters = FILTERS[label]
        filters = filters.copy()
        for key in filters:
            filters[key] = makerspace_id
        counts = {key: 0 for key in ("plaintext", "encrypted", "empty", "corrupt", "missing_key")}
        checkpoint = options["resume_after_pk"]
        history = key_history(makerspace_id)
        kept = []
        while True:
            ids = list(model.objects.filter(**filters, pk__gt=checkpoint).order_by("pk").values_list("pk", flat=True)[:options["batch_size"]])
            if not ids:
                break
            with ExitStack() as stack:
                from apps.encryption.preparation import prepare_tenants
                stack.enter_context(prepare_tenants([makerspace_id]))
                stack.enter_context(transaction.atomic())
                if options.get("fence_operation"):
                    stack.enter_context(fence_operation(options["fence_operation"]))
                if mutate:
                    assert_mapped_write_allowed(makerspace_id)  # the fence before the rows, in every writer's order
                rows = list(model.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
                for row in rows:
                    for field in fields_for_label(label):
                        raw = row.__dict__.get(field.field_name, "")
                        if raw in ("", None):
                            counts["empty"] += 1
                            continue
                        if is_envelope(raw) and not history.never_sealed(field, raw):
                            try:
                                # Attribute access authenticates and never falls back to plaintext.
                                if label == MANDATORY_SOURCE_LABEL:
                                    from apps.encryption.maintenance import decrypted_values
                                    decrypted_values(row, (field,))
                                else:
                                    getattr(row, field.field_name)
                            except PiiUnavailable as exc:
                                counts["missing_key" if exc.__class__.__name__ == "PiiKeyUnavailable" else "corrupt"] += 1
                            else:
                                counts["encrypted"] += 1
                            continue
                        counts["plaintext"] += 1
                    if mutate:
                        # save() uses the row PK + registry resolver and only encrypts source fields.
                        if label in IMMUTABLE_LABELS:
                            encrypt_immutable(row)
                        elif label in APPEND_ONLY_LABELS:
                            try:
                                if not encrypt_append_only(row, history):
                                    kept.append(row.pk)
                            except NotReadableAgain as exc:
                                raise CommandError(str(exc)) from exc
                        elif label == MANDATORY_SOURCE_LABEL:
                            # Intrinsic source ciphertext is not an optional mapper.
                            if not is_envelope(row.__dict__.get("source_dob_envelope")):
                                raise CommandError("Birth-date source ciphertext is mandatory.")
                        elif label == "integrations.MessagingConsent":
                            row.save(update_fields=["phone_e164"])
                        else:
                            row.save()
                checkpoint = rows[-1].pk if rows else ids[-1]
            self.stdout.write(f"checkpoint={checkpoint} plaintext={counts['plaintext']} encrypted={counts['encrypted']} empty={counts['empty']}")
        self.stdout.write(" ".join(f"{key}={value}" for key, value in counts.items()))
        if kept:
            raise CommandError("Not encrypted, because the typed text has the exact form of an encrypted value: "
                               f"{label} id {', '.join(map(str, kept))}")
        if counts["corrupt"] or counts["missing_key"] or (not settings.PII_ENCRYPTION_DUAL_READ and counts["plaintext"]):
            raise CommandError("Scoped PII verification failed.")
