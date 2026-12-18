"""Round 36, shard 03 (decisions 627, 760, 1016): event payouts - finance upload validation leases and the original download grant.

Both run in autocommit (``TRANSACTIONAL_CASES``: the source boundary lock and the mandatory-encrypted finance rows refuse an atomic block), on the New York world of
``round11_r33c_14_census_D04._bundle`` (the ``finance_bundle`` fixture as a plain function, built with the clock frozen at the scenario day start). The object store is a ``FinanceStorage`` READER DOUBLE
(``head`` / ``read`` / ``promote`` / ``reader``) passed to the real functions; the bytes are a real PNG so the real ``validate`` / ``scan`` (policy ``none``) run.

* ``attachment_processing.process``   an ``uploaded`` asset is validated only while (a) its 24 h life is not over: ``created_at + 24 h > now`` (equality is expired, nothing happens), (b) no lease holds it:
  ``lease_until > now`` blocks, ``<= now`` runs, the validation lease is ``now + 5 min``, a retryable store failure (503) re-leases ``min(60, 2 ** min(attempts, 6))`` ELAPSED minutes (2, 4, 8, 16, 32, 60, 60),
  and the promote step needs the lease still live: ``lease_until > now`` strict (``upload_lease_changed`` at the lease instant)
* ``downloads.response``              the original streams while ``now < expires_at`` (``asset_expired`` 410 from it on); the grant lives ``floor(min(3600 s, expires_at - now))`` whole seconds, so a final
  fraction of a second is a 410 response, and a held original streams for the full hour past its expiry
"""
from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r33c_14_census_D04 import _bundle
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)
MINUTE = timedelta(minutes=1)
SECOND = timedelta(seconds=1)
DAY = 24 * HOUR


def _png():
    from PIL import Image
    buffer = BytesIO()
    Image.new("RGB", (4, 4), "blue").save(buffer, format="PNG")
    return buffer.getvalue()


def _uploaded(bundle, data, *, created_at, lease_until=None, attempts=0):
    """A real ``uploaded`` FinanceAttachment of the bundle's tenant (a fresh receipt claim), its life and lease set by a queryset update."""
    from apps.payments.event_payouts.attachment_models import FinanceAttachment
    from apps.payments.event_payouts.cleanup_models import FinanceObjectCleanup
    suffix = uuid4().hex
    row = FinanceAttachment.objects.create(
        makerspace=bundle.space, event=bundle.event, event_id_snapshot=bundle.event.pk, event_title_snapshot=bundle.event.title, owner_member=bundle.owner,
        purpose="reimbursement_receipt", binding_kind="claim", binding_uuid=uuid4(), question_id="receipt", state="uploaded", generation=1, expected_bytes=len(data),
        declared_mime="image/png", original_filename="receipt.png", staging_key="finance/staging/" + suffix, object_key="finance/final/" + suffix, scan_status="pending",
        scanner_policy="none", retention_policy_revision=1, retention_days_snapshot=2555)
    FinanceObjectCleanup.objects.create(source_makerspace_id=bundle.space.pk, asset_id=row.pk, bucket="private-test", staging_key=row.staging_key, object_key=row.object_key)
    FinanceAttachment.objects.filter(pk=row.pk).update(created_at=created_at, lease_until=lease_until, attempts=attempts)
    return FinanceAttachment.objects.get(pk=row.pk)


def _storage(data, *, probe=None, fail=None, on_promote=None):
    """A reader double. ``probe(stage)`` observes the stored row mid-flight; ``fail`` raises that ``ContentError`` from ``head``; ``on_promote`` runs inside ``promote``."""
    from apps.payments.event_payouts.attachment_content import ContentError

    def head(key, version=None):
        if probe:
            probe("head")
        if fail:
            raise ContentError(*fail)
        return {"ContentLength": len(data), "ETag": "etag", "VersionId": "staging-1"}

    def promote(*, key, data, mime, digest):
        if on_promote:
            on_promote()
        return "final-1"
    return NS(head=head, read=lambda key, version=None, etag=None, maximum=None: data, promote=promote)


def _state(row):
    from apps.payments.event_payouts.attachment_models import FinanceAttachment
    return FinanceAttachment.objects.get(pk=row.pk)


def process(invoke, case, patch):
    from apps.payments.event_payouts import scan_policy
    from apps.payments.event_payouts.errors import PayoutError
    b = _bundle(patch, case)
    patch.setattr(scan_policy, "current", lambda: scan_policy.ScannerPolicy("none"))
    data = _png()
    end = case.bounds[1]
    # (a) the 24 h upload life: created_at + 24 h > now
    for at, runs in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        row = _uploaded(b, data, created_at=end - DAY)
        freeze(patch, at)
        assert invoke(row.pk, storage=_storage(data)) is runs, (case.name, at, "life")
        assert _state(row).state == ("ready" if runs else "uploaded"), (case.name, at, _state(row).state)
    # (b) a lease blocks only while lease_until > now
    now = case.now
    freeze(patch, now)
    for lease, runs in ((now + EDGE, False), (now, True), (now - EDGE, True)):
        row = _uploaded(b, data, created_at=now - HOUR, lease_until=lease)
        assert invoke(row.pk, storage=_storage(data)) is runs, (case.name, lease, "lease")
        assert _state(row).state == ("ready" if runs else "uploaded"), (case.name, lease, _state(row).state)
    # the validation lease is now + 5 min, taken before any I/O
    row = _uploaded(b, data, created_at=now - HOUR)
    seen = []
    assert invoke(row.pk, storage=_storage(data, probe=lambda stage: seen.append((_state(row).state, _state(row).lease_until)))) is True
    assert seen == [("validating", now + 5 * MINUTE)], (case.name, seen)
    # a retryable store failure re-leases min(60, 2 ** min(attempts, 6)) minutes after the failing call, and the lease is honoured to the instant
    row = _uploaded(b, data, created_at=now - HOUR)
    at = now
    for attempts, minutes in ((1, 2), (2, 4), (3, 8), (4, 16), (5, 32), (6, 60), (7, 60)):
        freeze(patch, at)
        assert invoke(row.pk, storage=_storage(data, fail=("scanner_unavailable", 503))) is False, (case.name, attempts)
        stored = _state(row)
        assert (stored.state, stored.attempts, stored.lease_until) == ("uploaded", attempts, at + minutes * MINUTE), (case.name, attempts, stored.state, stored.attempts, stored.lease_until)
        freeze(patch, stored.lease_until - EDGE)
        assert invoke(row.pk, storage=_storage(data, fail=("scanner_unavailable", 503))) is False
        assert _state(row).attempts == attempts, (case.name, attempts, "the lease still holds one microsecond early")
        at = stored.lease_until
    # promotion needs the validation lease still live: now < lease_until
    for lag, ok in ((5 * MINUTE - EDGE, True), (5 * MINUTE, False)):
        freeze(patch, now)
        row = _uploaded(b, data, created_at=now - HOUR)
        late = _storage(data, on_promote=lambda lag=lag: freeze(patch, now + lag))
        try:
            got = invoke(row.pk, storage=late)
            refused = None
        except PayoutError as error:
            got, refused = None, error.detail["code"]
        assert (got is True, refused) == ((True, None) if ok else (False, "upload_lease_changed")), (case.name, lag, got, refused)


def _attached(b, at, *, expires, held=False):
    from apps.payments.event_payouts.attachment_models import FinanceAttachment
    fields = {"expires_at": expires, "terminal_financial_at": expires - 30 * DAY}
    if held:
        fields.update(legal_hold_reason_code="legal_review", legal_hold_until=expires + 9 * DAY)
    FinanceAttachment.objects.filter(pk=b.asset.pk).update(**fields)


def response(invoke, case, patch):
    from apps.payments.event_payouts import downloads
    from apps.payments.event_payouts.errors import PayoutError
    from tests.payments.event_payouts.conftest import request_for
    b = _bundle(patch, case)
    granted = []
    patch.setattr(downloads, "stream_private", lambda **kwargs: granted.append(kwargs["not_after"]) or iter(()))
    expires = case.bounds[1]

    def call(at):
        freeze(patch, at)
        del granted[:]
        return invoke(request=request_for(b.actor, {"operation_id": uuid4()}), makerspace_id=b.space.pk, asset_id=b.asset.pk, storage=NS(reader=None))

    _attached(b, case.now, expires=expires)
    for at, not_after in ((expires - 2 * HOUR, expires - HOUR), (expires - 30 * MINUTE, expires), (expires - SECOND, expires), (expires - SECOND - SECOND // 2, expires - SECOND // 2)):
        result = call(at)
        assert result.status_code == 200 and granted == [not_after], (case.name, at, result.status_code, granted)
    fraction = call(expires - EDGE)  # authorised (now < expires_at) but no whole second is left: the grant floors to zero
    assert fraction.status_code == 410 and granted == [], (case.name, fraction.status_code, granted)
    try:
        call(expires)
        code = None
    except PayoutError as error:
        code = error.detail["code"]
    assert code == "asset_expired", (case.name, code)
    _attached(b, case.now, expires=expires, held=True)  # a held original streams past its expiry for the full hour
    late = expires + DAY
    result = call(late)
    assert result.status_code == 200 and granted == [late + HOUR], (case.name, result.status_code, granted)


_P = "payments.event_payouts."
_K = ((_P + "attachment_processing", "process", process), (_P + "downloads", "response", response))
CASES = {key(module, name): callable_case(key(module, name), fn) for module, name, fn in _K}
TRANSACTIONAL_CASES = frozenset(CASES)
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
