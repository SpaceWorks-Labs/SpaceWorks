"""Signed offline NFC access and append-only reconciliation (decision 321f).

The cache holds tenant-keyed digests for active, unrestricted members with offline access to the binding.
It defaults to 15 minutes, expires by the earliest listed grant, and omits grants ending within a minute.
Revocations apply on sync. Adapters fail closed on uncertainty, invalid signatures, or expiry.
"""
import hashlib
from datetime import datetime, timedelta, timezone as dt_timezone
from functools import partial
from uuid import UUID as OperationUUID

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound

from apps.devices.adapter_access import (
    OFFLINE_SWITCH, REPORT_IDENTITY, adapter_device, addressed_report_binding, locked_report_binding, require_adapters,
)
from apps.devices.adapters.caps.access_authorize import REASONS
from apps.devices.adapters.caps.access_cache import OFFLINE_BODY, OFFLINE_DECISION
from apps.devices.adapters.schema import errors, storage_errors
from apps.devices.models import AdapterAccessCache, AdapterAccessLog, AdapterCredential
from apps.devices.report_replay import intent_sha256, receipt_key_matches, scoped_receipt, target_audits, validation_before_lookup
from apps.devices.services_adapter_core import (CACHE_DOMAIN, AdapterError, audit_adapter, check,
                                                check_storage_envelope, current_kid, framed, sign)
from apps.devices.services_adapter_credentials import credential_at
from apps.devices.services_locks import signed_read_admission
from apps.devices.tagout_hold import held_out

MAX_ENTRIES = 5000
MAX_DECISIONS = OFFLINE_BODY["properties"]["decisions"]["maxItems"]
DEFAULT_TTL = 900
MAX_FUTURE_SECONDS = 300
MIN_ENTRY_SECONDS = 60
DEFAULT_MAX_AGE = 7 * 86400
RECONCILED = "devices.adapter_offline_decisions_reconciled"
OFFLINE_STORAGE = {**OFFLINE_BODY, "properties": {
    "decisions": {**OFFLINE_BODY["properties"]["decisions"], "items": OFFLINE_DECISION}}}


def ttl_seconds(binding):
    from apps.devices.services_adapter_safety import config_of
    value = config_of(binding).get("offline_cache_ttl_seconds") or getattr(settings, "ADAPTER_ACCESS_CACHE_TTL_SECONDS", DEFAULT_TTL)
    return max(60, min(int(value), 86400))


def _member_allowed(binding, member, now):
    from apps.devices.services_adapter_access import _entry_refusal
    if _entry_refusal(binding.makerspace, member) is not None:
        return False
    if binding.target_type == "machine" and binding.machine_id:
        from apps.machines.access_grants import can_use
        return can_use(member, binding.machine, now=now)[0]
    return binding.target_type in ("door", "space")


def _grant_until(binding, member, now):
    """When the member's machine access ends (None = no end): the cache never outlives the grant it lists."""
    if binding.target_type != "machine" or not binding.machine_id or binding.machine.open_to_all_members:
        return None
    from apps.machines.access_grants import live_grants_for
    machine = binding.machine
    ends = list(live_grants_for(member, binding.makerspace_id, now).filter(
        Q(machine_id=machine.pk) | Q(machine_type_id=machine.machine_type_id, machine__isnull=True)
    ).values_list("expires_at", flat=True))
    return None if not ends or None in ends else max(ends)


def allowed_entries(binding, now):
    """{digest: access end or None} for every credential the binding may admit offline."""
    rows = AdapterCredential.objects.select_related("user").filter(
        makerspace_id=binding.makerspace_id, kind="nfc", disabled_at__isnull=True, user__is_active=True
    ).order_by("pk")
    entries = {}
    if held_out(getattr(binding, "machine_id", None)):
        rows = rows.none()  # a tagged-out machine admits nobody, offline too
    for row in rows.iterator(chunk_size=500):
        if _member_allowed(binding, row.user, now):
            entries[row.digest] = _grant_until(binding, row.user, now)
            if len(entries) > MAX_ENTRIES:
                raise AdapterError("cache_too_large", "Too many credentials for an offline cache on this binding.", status_code=409)
    return entries


def allowed_digests(binding, now):
    return sorted(allowed_entries(binding, now))


def bounded(entries, issued, expires):
    """(sorted digests, expires): drop entries ending within a minute; end the list at the earliest remaining end."""
    kept = []
    for digest, until in entries.items():
        if until is not None and until.timestamp() < issued + MIN_ENTRY_SECONDS:
            continue
        if until is not None:
            expires = min(expires, int(until.timestamp()))
        kept.append(digest)
    return sorted(kept), expires


def canonical(binding_id, kid, version, issued, expires, digests):
    """The signed bytes: domain-separated and length-framed (``services_adapter_core.framed``)."""
    fingerprint = hashlib.sha256(",".join(digests).encode("utf-8")).hexdigest()
    return framed(CACHE_DOMAIN, binding_id, kid, version, issued, expires, fingerprint)


def build(principal, binding_id):
    gate = partial(require_adapters, child=OFFLINE_SWITCH)
    with signed_read_admission(principal, gate=gate, source_guard=True, writes=True) as device:
        binding = locked_report_binding(device, "access.cache", binding_id=binding_id)
        # Read the clock after the locks: a request that waited must not store an older version last.
        now = timezone.now()
        issued = int(now.timestamp())
        digests, expires = bounded(allowed_entries(binding, now), issued, issued + ttl_seconds(binding))
        version = issued
        AdapterAccessCache.objects.update_or_create(binding=binding, defaults={
            "makerspace_id": binding.makerspace_id, "version": version, "entry_count": len(digests),
            "issued_at": now, "expires_at": datetime.fromtimestamp(expires, tz=dt_timezone.utc)})
        audit_adapter(device.makerspace, device, "devices.adapter_access_cache_issued", meta={
            "binding_id": str(binding.pk), "entries": len(digests), "expires_at": expires})
        kid, signature = sign(canonical(binding.pk, current_kid(), version, issued, expires, digests))
        return {"binding_id": str(binding.pk), "kid": kid, "version": version, "issued_at": issued, "expires_at": expires,
                "entries": [{"digest": digest, "type": "nfc"} for digest in digests], "signature": signature}


def flag_for(binding, credential, decided, allowed):
    """Why a reported ALLOW looks wrong (L-A3), or None. A denial is never flagged: it opened nothing."""
    if not allowed:
        return None
    skew = timedelta(seconds=MAX_FUTURE_SECONDS)
    if credential is None or credential.created_at > decided + skew or (
            credential.disabled_at is not None and credential.disabled_at < decided - skew):
        return "digest_not_in_cache"
    issued = AdapterAccessCache.objects.filter(binding=binding).first()
    if issued is None:
        return "no_cache_issued"
    if decided > issued.expires_at + skew:
        return "cache_expired"
    return None


def _replay_decision(prior_digest, replay_digests, operation_id):
    # Rows without an intent digest cannot prove what the adapter originally reported.
    if prior_digest not in replay_digests:
        raise AdapterError("operation_conflict", gettext("This operation ID was already used."), status_code=409)
    return {"operation_id": operation_id, "result": "duplicate"}


def _same_operation_id(value, operation_id):
    try:
        return isinstance(value, str) and OperationUUID(value) == operation_id
    except ValueError:
        return False


def _reconciliation_proof(device, operation_id):
    audits = target_audits(device).filter(action=RECONCILED, actor__isnull=True).order_by("pk")
    proof = audits.filter(meta__operation_ids__contains=[str(operation_id)]).values_list("meta", "created_at").first()
    if proof is not None:
        return proof
    # Legacy audits kept the adapter's UUID spelling. Keep the server's audit time as the proof.
    for meta, recorded_at in audits.values_list("meta", "created_at").iterator():
        ids = meta.get("operation_ids")
        if isinstance(ids, list) and any(_same_operation_id(value, operation_id) for value in ids):
            return meta, recorded_at
    return {}, None


class _DecisionTooOld(Exception):
    pass


def _resolve_decision(device, binding, item, now, oldest, *, planned=None, recovering=False):
    wire_operation_id = item["operation_id"]
    parsed_operation_id = OperationUUID(wire_operation_id)
    operation_id = str(parsed_operation_id)
    wire_intent = {key: value for key, value in item.items() if key != "operation_id"}
    digest = intent_sha256({**wire_intent, "binding_id": str(binding.pk)})
    if planned is not None and (binding.pk, operation_id) in planned:
        return True, _replay_decision(planned[binding.pk, operation_id], (digest,), wire_operation_id)

    prior = scoped_receipt(AdapterAccessLog.objects.filter(
        makerspace_id=device.makerspace_id, device=device, binding=binding, operation_id=operation_id), recovering)
    if prior is not None:
        meta, recorded_at = _reconciliation_proof(device, parsed_operation_id)
        if (recorded_at is None or recorded_at >= binding.created_at) and receipt_key_matches(
                device, meta.get("key_version"), recorded_at=recorded_at):
            return True, _replay_decision(prior.intent_sha256 if prior.offline else None,
                                          (digest, intent_sha256(wire_intent)), wire_operation_id)

    _check_decision(item)
    decided = datetime.fromtimestamp(item["decided_at"], tz=dt_timezone.utc)
    if decided > now + timedelta(seconds=MAX_FUTURE_SECONDS):
        raise AdapterError("observed_in_future", "The decision time is in the future.")
    if decided < oldest:
        raise _DecisionTooOld()
    if recovering:
        raise NotFound()
    return False, (operation_id, digest, decided)


def _prepare_batch(device, body, now, oldest):
    results, fresh, planned = [], [], {}
    # Phase 1: Resolve in-scope receipts and validate all fresh decisions without writing.
    for index, item in enumerate(body["decisions"]):
        with validation_before_lookup(partial(_check_decision, item)) as require_valid:
            if errors(REPORT_IDENTITY, item, limit=1, storage=False):
                require_valid()
            binding = addressed_report_binding(device, "access.cache", item)
        try:
            repeated, decision = _resolve_decision(device, binding, item, now, oldest, planned=planned)
        except _DecisionTooOld:
            results.append({"operation_id": item["operation_id"], "result": "rejected", "code": "decided_too_old"})
            continue
        if repeated:
            results.append(decision)
            continue
        operation_id, digest, _decided = decision
        planned[binding.pk, operation_id] = digest
        fresh.append((index, binding, item, decision))
        results.append({"operation_id": item["operation_id"], "result": "stored"})

    # Phase 2: Refuse cross-binding claims, including collisions inside the batch.
    seen = set()
    claims = AdapterAccessLog.objects.filter(makerspace_id=device.makerspace_id, device=device)
    for _index, _binding, _item, (operation_id, _digest, _decided) in fresh:
        if operation_id in seen or claims.filter(operation_id=operation_id).exists():
            raise NotFound()
        seen.add(operation_id)
    return results, fresh


def _check_decision(item):
    check(OFFLINE_DECISION, item, label="offline decision")


def _check_offline_storage(body):
    if storage_errors(OFFLINE_STORAGE, body, limit=1):
        check_storage_envelope(OFFLINE_BODY, body, label="offline decisions")
        for item in body["decisions"]:
            _check_decision(item)


def reconcile(principal, body):
    """Record offline decisions once per operation, rejecting future or stale reports and auditing suspicious allows."""
    # The batch envelope precedes the integration gate. Decision fields are checked after it.
    check_storage_envelope(OFFLINE_BODY, body, label="offline decisions")
    require_adapters(principal.makerspace_id)
    _check_offline_storage(body)
    check(OFFLINE_BODY, body, label="offline decisions")
    now = timezone.now()
    oldest = now - timedelta(seconds=int(getattr(settings, "ADAPTER_OFFLINE_MAX_AGE_SECONDS", DEFAULT_MAX_AGE)))
    stored = []
    with transaction.atomic():
        device = adapter_device(principal, lock=True)
        results, fresh = _prepare_batch(device, body, now, oldest)
        for index, binding, item, (operation_id, digest, decided) in fresh:
            credential = credential_at(device.makerspace_id, item["digest"], decided) \
                if item.get("digest") else None
            reason = item.get("reason") if item.get("reason") in REASONS else (
                "ok" if item["allowed"] else "offline_denied")
            try:
                with transaction.atomic():
                    AdapterAccessLog.objects.create(
                        makerspace=device.makerspace, device=device, binding=binding,
                        member=credential.user if credential else None, credential_type="nfc",
                        allowed=item["allowed"], reason=reason[:48], offline=True,
                        operation_id=item["operation_id"], intent_sha256=digest, created_at=decided)
            except IntegrityError as exc:
                if getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None) != "adapter_access_offline_once":
                    raise
                _check_offline_storage(body)
                _, results[index] = _resolve_decision(device, binding, item, now, oldest, recovering=True)
                continue
            flag = flag_for(binding, credential, decided, item["allowed"])
            if flag:
                audit_adapter(device.makerspace, device, "devices.adapter_offline_decision_flagged", meta={
                    "binding_id": str(binding.pk), "operation_id": item["operation_id"], "flag": flag,
                    "decided_at": item["decided_at"], "received_at": int(now.timestamp())})
            AdapterAccessCache.objects.filter(binding=binding).update(reconciled_at=now)
            stored.append(operation_id)
        if stored:
            audit_adapter(device.makerspace, device, RECONCILED, meta={
                "count": len(stored), "received_at": int(now.timestamp()), "operation_ids": stored,
                "key_version": device.key_version})
    return {"results": results}


def status_for(binding):
    row = AdapterAccessCache.objects.filter(binding=binding).first()
    if row is None:
        return None
    return {"version": row.version, "entry_count": row.entry_count, "issued_at": row.issued_at,
            "expires_at": row.expires_at, "reconciled_at": row.reconciled_at}


__all__ = ["OFFLINE_SWITCH", "build", "reconcile", "status_for", "allowed_digests"]
