"""Database-aware enabled-mode preflight, shared by HTTP and worker boot."""

from django.apps import apps
from django.conf import settings
from django.db.models import Exists, OuterRef

from apps.encryption.blind_index import active_generation
from apps.encryption.crypto import ENVELOPE_PREFIX, PiiUnavailable
from apps.encryption.key_references import named_in, reference_to
from apps.encryption.look_alikes import can_be_typed, key_history, named_version
from apps.encryption.models import MakerspaceEncryptionKey, PiiBlindIndex
from apps.encryption.registry import all_fields
from apps.encryption.services import unwrap_dek


def _typed(histories, field, owner, version):
    """Text a person typed can name a key its space never had; that must not stop the server."""
    if not can_be_typed(field):
        return False
    if owner not in histories:
        histories[owner] = key_history(owner)
    return not histories[owner].had(named_version(f"{ENVELOPE_PREFIX}{version}:"))


def assert_ready(*, strict=False):
    from .checks import check_pii_wrapping_configuration
    if check_pii_wrapping_configuration(None):
        raise PiiUnavailable()
    generation = None
    if settings.PII_ENCRYPTION_ENABLED:
        generation = active_generation()
        if PiiBlindIndex.objects.exclude(search_generation=generation).exists():
            raise PiiUnavailable()
        from apps.events.models import EventRegistration
        if EventRegistration.objects.exclude(email_hash_generation__isnull=True).exclude(email_hash_generation=generation).exists():
            raise PiiUnavailable()
    # Existing envelopes imply an owning tenant must have precisely one live DEK,
    # and every retained version needs an authenticated broker preflight. A disabled version is
    # the normal end of a rotation and is skipped, unless a stored value still names it.
    named, histories = set(), {}
    for field in all_fields():
        if not settings.PII_ENCRYPTION_ENABLED and not field.encryption_required:
            continue
        rows = apps.get_model(field.model_label).objects.all()
        envelopes = {f"{field.field_name}__startswith": ENVELOPE_PREFIX}
        present = rows.filter(**{f"{field.field_name}__isnull": False}).exclude(**{field.field_name: ""})
        if field.encryption_required and present.exclude(**envelopes).exists():
            raise PiiUnavailable()
        path = field.makerspace_path.replace(".", "__")
        named.update((owner, version) for owner, version in rows.filter(**envelopes).order_by()
                     .values_list(path, named_in(field.field_name)).distinct()
                     if not _typed(histories, field, owner, version))
        if strict and generation is not None and field.index_kind in {"bloom", "bloom_exact"}:
            indexes = PiiBlindIndex.objects.filter(
                model_label=field.model_label, object_id=OuterRef("pk"),
                field_name=field.field_name, search_generation=generation,
            )
            if present.filter(~Exists(indexes)).exists():
                raise PiiUnavailable()
    for makerspace_id in {owner for owner, _version in named}:
        keys = list(MakerspaceEncryptionKey.objects.filter(makerspace_id=makerspace_id))
        if sum(key.status == key.Status.ACTIVE for key in keys) != 1:
            raise PiiUnavailable()
        for key in keys:
            if key.status != key.Status.DISABLED:
                unwrap_dek(key)
            elif (makerspace_id, str(key.version)) in named or (
                    strict and reference_to(makerspace_id, key.version) is not None):
                raise PiiUnavailable()  # strict also reads the append-only history
