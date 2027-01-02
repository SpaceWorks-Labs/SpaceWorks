"""Per-object H1-ledger effects for D7 target object loading."""

import hashlib
import re

from apps.core.lock_order import lock_makerspace
from apps.makerspaces import limits
from django.conf import settings
from django.db import transaction

from .tenant_restore_types import ObjectEntry, TenantRestoreRefused


SHA256 = re.compile(r"^[0-9a-f]{64}$")


def object_phase(index, entry):
    return f"object-load-{index:06d}-{entry.sha256[:12]}"


def object_phases(entries):
    return tuple(object_phase(index, entry) for index, entry in enumerate(entries))


def validate_object_plan(entries, *, destination_prefix):
    if (
        not isinstance(destination_prefix, str)
        or not destination_prefix
        or destination_prefix.startswith("/")
        or ".." in destination_prefix.split("/")
    ):
        raise TenantRestoreRefused("The object destination prefix is not dedicated.")
    seen = set()
    for entry in entries:
        if (
            not isinstance(entry, ObjectEntry)
            or not isinstance(entry.sha256, str)
            or not SHA256.fullmatch(entry.sha256)
            or not isinstance(entry.bucket, str)
            or not entry.bucket
            or not isinstance(entry.key, str)
            or ".." in entry.key.split("/")
        ):
            raise TenantRestoreRefused("The target object manifest is invalid.")
        identity = (entry.bucket, entry.key)
        if identity in seen or not entry.key.startswith(destination_prefix.rstrip("/") + "/"):
            raise TenantRestoreRefused("The target object prefix is shared or duplicated.")
        if (
            isinstance(entry.size, bool)
            or not isinstance(entry.size, int)
            or entry.size < 0
            or not isinstance(entry.member, str)
            or not entry.member
        ):
            raise TenantRestoreRefused("The target object manifest is incomplete.")
        seen.add(identity)
    return tuple(entries)


def _detail(entry, outcome, accepted_size):
    return {
        "bucket": entry.bucket,
        "key": entry.key,
        "digest": entry.sha256,
        "outcome": outcome,
        "accepted_size": accepted_size,
    }


def _incomplete_begun(ledger, phase):
    records = ledger.records()
    done = {
        (item["phase"], item["attempt"])
        for item in records if item["state"] == "done"
    }
    begun = [
        item for item in records
        if item["phase"] == phase
        and item["state"] == "begun"
        and (item["phase"], item["attempt"]) not in done
    ]
    return begun[-1] if begun else None


def _charge_accepted_bytes(ledger, makerspace, current_phase):
    """Advance the reset counter to the durable, observed object-byte watermark."""
    accepted = {}
    details = {}
    for record in ledger.records():
        if record["state"] != "begun" or not record["phase"].startswith("object-load-"):
            continue
        size = record["detail"].get("accepted_size")
        if record["phase"] == current_phase or size is not None:
            accepted[record["phase"]] = size
            details[record["phase"]] = record["detail"]
    if any(
        isinstance(size, bool) or not isinstance(size, int) or size < 0
        for size in accepted.values()
    ):
        raise TenantRestoreRefused("Accepted object-byte accounting is incomplete.")

    expected = sum(accepted.values())
    makerspace.refresh_from_db(fields=("storage_bytes_used",))
    if makerspace.storage_bytes_used > expected:
        raise TenantRestoreRefused(
            "Restored object-byte accounting exceeds its durable watermark."
        )
    delta = expected - makerspace.storage_bytes_used
    event_total = 0
    if delta and not limits.is_self_host():
        from .event_asset_import import canonical_asset
        event_total = sum(size for phase, size in accepted.items() if canonical_asset(
            tenant_id=makerspace.pk, key=details[phase]["key"], size=size,
            digest=details[phase]["digest"], bucket_kind=("private" if
                details[phase]["bucket"] == settings.AWS_STORAGE_BUCKET_NAME
                else "public_image")))
    if not event_total:
        # No event-pool bytes: the shared limits seam owns the count and its cap. The restored space is
        # still importing, so it is counted under its own lock instead of ordinary write admission.
        _count_ordinary(makerspace, delta)
        return
    # Imported rows are not yet published into receipts. Prove the ordinary
    # portion fits its own base allowance while event bytes keep their pool.
    from apps.makerspaces.limits_core import resource_limit
    cap = resource_limit(makerspace, "storage")
    if cap is not None and expected - event_total > cap:
        raise TenantRestoreRefused("Restored ordinary bytes exceed the target storage allowance.")
    from django.db.models import F
    type(makerspace).objects.filter(pk=makerspace.pk).update(storage_bytes_used=F("storage_bytes_used") + delta)


@transaction.atomic
def _count_ordinary(makerspace, size):
    from .event_asset_import import require_importing

    target = lock_makerspace(makerspace.pk, role="lock_only", no_key=True)
    require_importing(target)
    limits.charge_storage_locked(target, size)


def load_object(ledger, store, artifact, entry, *, index, makerspace):
    """Record the chosen outcome before a write and resume only missing bytes."""
    phase = object_phase(index, entry)
    prior = _incomplete_begun(ledger, phase)
    existing = store.digest(entry.bucket, entry.key)
    if existing is not None and existing[1] != entry.sha256:
        raise TenantRestoreRefused("Existing target object bytes have a different SHA-256.")
    if existing is not None:
        if prior is not None:
            prior_size = prior["detail"].get("accepted_size")
            if prior_size is None:
                prior = ledger.begin(
                    phase,
                    _detail(entry, prior["detail"]["outcome"], existing[0]),
                )
            elif prior_size != existing[0]:
                raise TenantRestoreRefused("Accepted target object size changed during resume.")
            _charge_accepted_bytes(ledger, makerspace, phase)
            ledger.finish(prior, prior["detail"])
            return prior["detail"]["outcome"]
        begun = ledger.begin(phase, _detail(entry, "accepted_existing", existing[0]))
        _charge_accepted_bytes(ledger, makerspace, phase)
        ledger.finish(begun)
        return "accepted_existing"

    payload = artifact.object_bytes(entry)
    if len(payload) != entry.size or hashlib.sha256(payload).hexdigest() != entry.sha256:
        raise TenantRestoreRefused("Artifact object bytes do not match their manifest.")
    accepted_size = len(payload)
    begun = ledger.begin(
        phase, _detail(entry, "created_by_this_run", accepted_size)
    )
    store.put(entry, payload)
    if store.digest(entry.bucket, entry.key) != (accepted_size, entry.sha256):
        raise TenantRestoreRefused("Target object write did not preserve SHA-256.")
    _charge_accepted_bytes(ledger, makerspace, phase)
    ledger.finish(begun)
    return "created_by_this_run"


def rollback_created_objects(ledger, store):
    """Never delete accepted-existing bytes, even if the later restore aborts."""
    removed = []
    identities = set()
    for record in ledger.records():
        detail = record["detail"]
        if detail.get("outcome") != "created_by_this_run":
            continue
        identity = (detail.get("bucket"), detail.get("key"), detail.get("digest"))
        if None not in identity:
            identities.add(identity)
    for bucket, key, digest in sorted(identities):
        existing = store.digest(bucket, key)
        if existing is None:
            continue
        if existing[1] != digest:
            raise TenantRestoreRefused(
                "A run-created target object changed; automatic rollback is unsafe."
            )
        store.delete(bucket, key)
        removed.append((bucket, key))
    return tuple(removed)
