"""Mapped model save/read boundary for scoped encrypted PII."""

from django.conf import settings
from django.db import connection, models, transaction

from apps.encryption.crypto import encrypt, is_envelope
from apps.encryption.look_alikes import open_value, settle_typed, settle_update
from apps.encryption.registry import field_for, fields_for, makerspace_id_for
from apps.encryption.services import get_dek, get_or_create_active_dek
from apps.encryption.tenant_preparation import mandatory_write_context, prepared_tenant_key
from .events_admission import require_instance


def _encrypts(item):
    return settings.PII_ENCRYPTION_ENABLED or item.encryption_required


class ScopedPiiQuerySet(models.QuerySet):
    def _guard(self, names):
        if any(item and _encrypts(item) for item in (field_for(self.model, name) for name in names)):
            raise RuntimeError("Mapped PII fields require model.save().")

    def update(self, **kwargs):
        self._guard(kwargs)
        return super().update(**settle_update(self.model, kwargs))

    def bulk_update(self, objs, fields, **kwargs):
        self._guard(fields)
        objs = tuple(objs)
        for obj in objs:
            settle_typed(obj, fields)
        return super().bulk_update(objs, fields, **kwargs)

    def bulk_create(self, objs, **kwargs):
        if any(_encrypts(item) for item in fields_for(self.model)):
            raise RuntimeError("Mapped PII models require model.save().")
        objs = list(objs)
        for obj in objs:
            settle_typed(obj)
        return super().bulk_create(objs, **kwargs)


class ScopedPiiManager(models.Manager.from_queryset(ScopedPiiQuerySet)):
    pass


class ScopedPiiModelMixin(models.Model):
    """Keeps DB envelopes in ``__dict__`` and exposes verified plaintext attributes."""

    objects = ScopedPiiManager()

    class Meta:
        abstract = True

    def __setattr__(self, name, value):
        """A caller assignment invalidates a prior decrypted read cache.

        Concrete models such as Booking normalize attributes before delegating to
        this mixin's ``save``; without this invalidation that normalization can
        read a stale plaintext cache and accidentally restore the old value.
        """
        if not name.startswith("_"):
            try:
                mapped = field_for(self, name)
            except (AttributeError, TypeError):
                mapped = None
            if mapped is not None:
                if is_envelope(value) and not self._state.adding:
                    current = self.__dict__.get("_pii_plain_values", {}).get(name)
                    if value in (current, self.__dict__.get(name)):
                        return  # the value the row already has
                    self.__dict__.setdefault("_pii_typed", set()).add(name)
                elif "_pii_typed" in self.__dict__:
                    self.__dict__["_pii_typed"].discard(name)
                for cache_name in (
                    "_pii_plain_values", "_pii_raw_values", "_pii_original_plain_values",
                ):
                    cache = self.__dict__.get(cache_name)
                    if cache is not None:
                        cache.pop(name, None)
                # ORM hydration assigns fields while _state.adding is True.
                # Later explicit assignments are fresh plaintext, not legacy DB
                # values. Concrete save() methods must be able to normalize and
                # validate them before this mixin encrypts the write.
                if not self._state.adding and not is_envelope(value):
                    self.__dict__.setdefault("_pii_plain_values", {})[name] = value
        super().__setattr__(name, value)

    def __getattribute__(self, name):
        value = super().__getattribute__(name)
        if name.startswith("_") or self.__dict__.get("_pii_writing"):
            return value
        field = field_for(self, name)
        if field is not None:
            require_instance(self, field)
        if field is None or value in ("", None):
            return value
        if not _encrypts(field) and not is_envelope(value):
            return value
        from .preparation import require_prepared_for_programme
        require_prepared_for_programme(makerspace_id_for(self, field))
        plain = self.__dict__.setdefault("_pii_plain_values", {})
        if name in plain:
            return plain[name]
        if not is_envelope(value):
            # Validation and model normalization precede the encrypted INSERT.
            # Strict mode rejects persisted legacy plaintext; a new instance's
            # caller-supplied values have not crossed the storage boundary yet.
            if self._state.adding:
                return value
            if settings.PII_ENCRYPTION_DUAL_READ and not field.encryption_required:
                plain[name] = value
                return value
            from apps.encryption.crypto import LegacyPlaintextRejected
            raise LegacyPlaintextRejected()
        makerspace_id = makerspace_id_for(self, field)
        decrypted, sealed = open_value(
            self, field, value, lambda version: get_dek(makerspace_id, version, mandatory=field.encryption_required))
        if not sealed:
            # Typed text that only looks encrypted: plain text, under the rules for plain text.
            if _encrypts(field) and not self._state.adding and not settings.PII_ENCRYPTION_DUAL_READ:
                from apps.encryption.crypto import LegacyPlaintextRejected
                raise LegacyPlaintextRejected()
            return decrypted
        plain[name] = decrypted
        self.__dict__.setdefault("_pii_raw_values", {})[name] = value
        self.__dict__.setdefault("_pii_original_plain_values", {})[name] = decrypted
        return decrypted

    def refresh_from_db(self, using=None, fields=None, **kwargs):
        fields = None if fields is None else list(fields)
        # Django copies attributes from a freshly hydrated instance. Mapped
        # attributes are authenticated/decrypted on that read, then __setattr__
        # caches the fresh plaintext here. Clear stale entries BEFORE that copy;
        # clearing afterwards makes strict reads reject these verified values.
        for cache_name in ("_pii_plain_values", "_pii_raw_values", "_pii_original_plain_values"):
            if fields is None:
                self.__dict__.pop(cache_name, None)
            else:
                cache = self.__dict__.get(cache_name, {})
                for name in fields:
                    cache.pop(name, None)
        result = super().refresh_from_db(using=using, fields=fields, **kwargs)
        self.__dict__.get("_pii_typed", set()).difference_update(
            [item.field_name for item in fields_for(self)] if fields is None else fields)
        # The copy goes through getattr, which decrypts mapped values. Put the stored
        # envelopes back for the refreshed mapped fields (and drop their now-stale
        # plaintext cache), or a later read would see persisted plaintext and, for
        # mandatory fields, refuse it as legacy data.
        mapped = [item.field_name for item in fields_for(self)
                  if fields is None or item.field_name in fields]
        if mapped and self.pk is not None:
            rows = (kwargs.get("from_queryset") or type(self)._base_manager).using(using or self._state.db)
            stored = rows.filter(pk=self.pk).values(*mapped).first()
            if stored:
                for cache_name in ("_pii_plain_values", "_pii_raw_values", "_pii_original_plain_values"):
                    cache = self.__dict__.get(cache_name, {})
                    for name in mapped:
                        cache.pop(name, None)
                self.__dict__.update(stored)
        return result

    def _reserve_pk(self):
        pk_field = self._meta.pk
        with connection.cursor() as cursor:
            cursor.execute("SELECT nextval(pg_get_serial_sequence(%s, %s))", [self._meta.db_table, pk_field.column])
            self.pk = cursor.fetchone()[0]

    def _mapped_values_for_save(self, update_fields, *, is_new=False):
        mapped = fields_for(self)
        deferred = set() if is_new else self.get_deferred_fields()
        return [
            item for item in mapped
            if item.field_name not in deferred
            and (update_fields is None or item.field_name in update_fields)
            and not (item.model_label == "integrations.EmailLog" and self.makerspace_id is None)
        ]

    def _is_platform_plain_row(self):
        return fields_for(self)[0].model_label == "integrations.EmailLog" and self.makerspace_id is None

    def _requires_mapped_write_fence(self, update_fields, *, is_new):
        mapped = fields_for(self)
        return bool(mapped) and (
            is_new
            or update_fields is None
            or any(item.field_name in update_fields for item in mapped)
        )

    def _mapped_write_fence_makerspace_id(self):
        return makerspace_id_for(self, fields_for(self)[0])

    def full_clean(self, exclude=None, **kwargs):
        settle_typed(self, {field.field_name for field in fields_for(self)} - set(exclude or ()))
        return super().full_clean(exclude=exclude, **kwargs)

    def save(self, *args, **kwargs):
        if settings.PII_ENCRYPTION_ENABLED and not fields_for(self):
            # Backstop for the fail-OPEN gap; see UnmappedPiiModel. Every mixin
            # subclass is registered, so this never fires in a checked process.
            from apps.encryption.crypto import UnmappedPiiModel

            raise UnmappedPiiModel(
                f"{type(self)._meta.label} has no scoped-PII registration."
            )
        update_fields = kwargs.get("update_fields")
        update_fields = None if update_fields is None else set(update_fields)
        is_new = self._state.adding
        settle_typed(self, update_fields)
        if (settings.PII_ENCRYPTION_ENABLED and self._requires_mapped_write_fence(update_fields, is_new=is_new)
                and not self._is_platform_plain_row()):
            # Only a write of mapped columns needs key custody; a status-only
            # update under event locks touches no envelope and needs no keys.
            # A platform mail intent (no makerspace) stores nothing encrypted, so it
            # has no tenant key to prepare (the staff-grant revoke notice queues one
            # inside the locked event transaction).
            from .preparation import require_prepared_for_programme
            require_prepared_for_programme(self._mapped_write_fence_makerspace_id())
        fence_required = self._requires_mapped_write_fence(
            update_fields, is_new=is_new
        )
        mapped = fields_for(self)
        if not any(_encrypts(item) for item in mapped):
            if not fence_required:
                return super().save(*args, **kwargs)
            with transaction.atomic():
                from apps.encryption.write_fence import assert_mapped_write_allowed

                assert_mapped_write_allowed(self._mapped_write_fence_makerspace_id())
                return super().save(*args, **kwargs)

        # Encryption and the fence share this transaction so a close waits for the
        # complete mapped INSERT/UPDATE, not merely the preflight query.
        with mandatory_write_context(self, mapped), transaction.atomic():
            if fence_required:
                from apps.encryption.write_fence import assert_mapped_write_allowed

                assert_mapped_write_allowed(self._mapped_write_fence_makerspace_id())
            if is_new and self.pk is None:
                self._reserve_pk()
            from apps.encryption.blind_index import active_generation, sync_event_hash, upsert_index

            generation = active_generation() if any(item.index_kind != "none" and _encrypts(item) for item in mapped) else None
            encrypted, restore = {}, {}
            for item in self._mapped_values_for_save(update_fields, is_new=is_new):
                if not _encrypts(item):
                    continue
                raw = self.__dict__.get(item.field_name, "")
                makerspace_id = makerspace_id_for(self, item)
                if is_envelope(raw):
                    # Loaded ciphertext not reassigned in memory: prefer the cached decrypt. Text that
                    # only looks encrypted comes back as itself and is encrypted below like other text.
                    cached = self.__dict__.get("_pii_plain_values", {})
                    plaintext = cached[item.field_name] if item.field_name in cached else open_value(
                        self, item, raw,
                        lambda version: get_dek(makerspace_id, version, mandatory=item.encryption_required))[0]
                else:
                    # A direct `obj.field = value` (or restored plaintext) is the source of
                    # truth; the decrypt cache may be stale after reassignment, so never
                    # prefer it over the current in-memory plaintext.
                    plaintext = raw
                original = self.__dict__.get("_pii_original_plain_values", {}).get(item.field_name)
                raw_saved = self.__dict__.get("_pii_raw_values", {}).get(item.field_name)
                if raw_saved and plaintext == original:
                    encrypted[item.field_name] = raw_saved
                else:
                    if plaintext not in ("", None):
                        if item.encryption_required:
                            active = prepared_tenant_key(makerspace_id)
                            key_version = active.version
                        else:
                            active = get_or_create_active_dek(makerspace_id)
                            key_version = active.key.version
                        encrypted[item.field_name] = encrypt(plaintext.encode("utf-8"), active.dek, key_version=key_version, makerspace_id=makerspace_id, table=self._meta.db_table, pk=self.pk, field=item.field_name)
                    else:
                        encrypted[item.field_name] = plaintext
                restore[item.field_name] = plaintext
            self.__dict__.update(encrypted)
            event_email = next((item for item in self._mapped_values_for_save(update_fields, is_new=is_new)
                                if item.index_kind == "event_exact"), None)
            if event_email is not None:
                sync_event_hash(self, restore.get(event_email.field_name, ""), generation)
                if update_fields is not None:
                    update_fields.update({"email_exact_hash", "email_hash_generation"})
                    kwargs["update_fields"] = update_fields
            self.__dict__["_pii_writing"] = True
            if is_new:
                kwargs["force_insert"] = True
            try:
                result = super().save(*args, **kwargs)
            finally:
                self.__dict__.pop("_pii_writing", None)
                self.__dict__.update(restore)
            self.__dict__.setdefault("_pii_plain_values", {}).update(restore)
            self.__dict__.setdefault("_pii_raw_values", {}).update(encrypted)
            self.__dict__.setdefault("_pii_original_plain_values", {}).update(restore)
            for item in self._mapped_values_for_save(update_fields, is_new=is_new):
                if _encrypts(item) and item.index_kind != "none":
                    upsert_index(self, item, restore.get(item.field_name, ""), generation)
            return result
