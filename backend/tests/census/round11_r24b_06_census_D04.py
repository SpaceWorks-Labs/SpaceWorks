"""Round 24B shard 06 (decisions 627, 760, 996): event-payout finance storage, downloads, authority and dashboard ageing.

Everything is an ELAPSED duration on an absolute instant (24 h upload life, retention days after a terminal anchor, 900 s upload / download windows, the 8 / 31 day
ageing cut-offs), probed one microsecond either side of the scenario's New York day end:

* ``attachment_workflow.expire_locked``     abandoned = ``created_at + 24 h <= now``; otherwise ``expires_at <= now`` (both inclusive)
* ``attachment_workflow.close_binding_locked``  ``expires_at = terminal_at + retention_days`` as exact elapsed days
* ``attachment_workflow.discard_locked``    ``expired_at`` and the cleanup ``next_attempt_at`` are the call instant
* ``attachment_uploads.presign``            the presign lives ``min(900 s, upload life left)`` floored to whole seconds; no seconds left = ``asset_expired``
* ``attachment_storage.FinanceStorage.initialize``  ``ExpiresIn`` = ``min(900, whole seconds to not_after)``; none left = ``asset_expired``
* ``downloads.authorized``                  a held-free original is readable while ``now < expires_at`` (strict)
* ``authority.authorize``                   a session token is live while ``exp > now`` (strict)
* ``dashboard.project``                     ageing buckets: ``0-7`` = created ``>= now - 8 d``, ``8-30`` = ``>= now - 31 d`` and older, ``31+`` older still
"""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r22b_03_census_D04 import _outcome, _row, silence
from tests.census.round11_r24b_world_census_D04 import DAY, edges, fill, freeze, key, mk_world, stamp

EDGE = timedelta(microseconds=1)
UPLOAD_LIFE = timedelta(hours=24)


def _cleanup(patch, locator):
    patch.setattr("apps.payments.event_payouts.cleanup_models.FinanceObjectCleanup",
                  NS(objects=NS(select_for_update=lambda: NS(get=lambda **kw: locator))))


def _asset(**given):
    values = dict(attached_at=None, expires_at=None, terminal_financial_at=None, binding_kind="claim", lease_token=1, lease_until=1, pk=3,
                  version=0, makerspace=None, obligation_id=None, state="ready", purpose="reimbursement_receipt", retention_days_snapshot=2555)
    values.update(given)
    return _row(**values)


def expire(invoke, case, patch):
    from apps.payments.event_payouts import attachment_workflow as module
    silence(patch, module, "record")
    end, probes = edges(case)
    for at, due in zip(probes, (False, True, True), strict=True):
        locator = NS(next_attempt_at=None, save=lambda **kw: None)
        _cleanup(patch, locator)
        abandoned = _asset(created_at=end - UPLOAD_LIFE)
        assert (_outcome(lambda: invoke(abandoned, obligation=None, now=at, abandoned=True)) == "ok") is due, (case.name, at, "abandoned")
        assert (abandoned.state == "expired") is due and (locator.next_attempt_at == at) is due, (case.name, at)
        retained = _asset(created_at=end - 9 * UPLOAD_LIFE, terminal_financial_at=end - DAY, expires_at=end)
        assert (_outcome(lambda: invoke(retained, obligation=None, now=at)) == "ok") is due, (case.name, at, "retention")
        assert (retained.state == "expired") is due, (case.name, at)


class _Rows(list):
    def filter(self, **kw):
        return self

    def select_for_update(self):
        return self

    def order_by(self, *names):
        return list(self)


def close_binding(invoke, case, patch):
    from apps.payments.event_payouts import attachment_workflow as module
    silence(patch, module, "record")
    end, probes = edges(case)
    for anchor in probes:
        row = _asset(retention_days_snapshot=90)
        patch.setattr(module, "FinanceAttachment", NS(objects=_Rows([row])))
        invoke(makerspace_id=1, binding_kind="claim", binding_uuid="b", terminal_at=anchor, reason_code="review_complete", operation_id="op")
        assert row.terminal_financial_at == anchor and row.expires_at == anchor + timedelta(days=90), (case.name, anchor)
        payee = _asset(purpose="reimbursement_payee_document", retention_days_snapshot=30)
        patch.setattr(module, "FinanceAttachment", NS(objects=_Rows([payee])))
        invoke(makerspace_id=1, binding_kind="payee", binding_uuid="b", terminal_at=anchor, reason_code="review_complete", operation_id="op")
        assert payee.expires_at == anchor + timedelta(days=30), (case.name, anchor)


def discard(invoke, case, patch):
    from apps.payments.event_payouts import attachment_workflow as module
    silence(patch, module, "record")
    end, probes = edges(case)
    for at in probes:
        freeze(patch, at)
        locator = NS(next_attempt_at=None, save=lambda **kw: None)
        _cleanup(patch, locator)
        row = _asset(state="ready", legal_hold_reason_code="", legal_hold_until=None, created_at=end)
        invoke(row, actor=None)
        assert row.state == "expired" and row.expired_at == at and locator.next_attempt_at == at, (case.name, at)


def presign(invoke, case, patch):
    from apps.payments.event_payouts import attachment_uploads as module
    from apps.makerspaces.private_upload_transport import PrivateTransportError
    end, probes = edges(case)
    patch.setattr(module, "asset_bucket", lambda pk: "bucket")
    created = end + timedelta(seconds=1) - UPLOAD_LIFE  # the 24 h upload life ends one second after the day end
    for at, lives in zip(probes, (True, True, False), strict=True):
        freeze(patch, at)
        seen = []
        storage = NS(initialize=lambda upload: (seen.append(upload.not_after), NS(method="POST", url="u", fields={}, expires_at=upload.not_after))[1])
        row = NS(state="initiated", created_at=created, pk=4, staging_key="k", generation=1, declared_mime="image/png", expected_bytes=5)
        try:
            invoke(row, storage=storage)
            got = True
        except PrivateTransportError:
            got = False
        assert got is lives, (case.name, at)
        if lives:
            assert seen == [at + timedelta(seconds=1)], (case.name, at, seen)


def initialize(invoke, case, patch):
    from apps.makerspaces.private_upload_transport import PrivateTransportError
    from apps.payments.event_payouts import attachment_storage
    end, probes = edges(case)
    for at in probes:
        freeze(patch, at)
        sent, admitted = [], []
        # fd9ce6d24: upload admission wraps the signing; it must see the same lifetime.
        patch.setattr(attachment_storage, "direct_upload", lambda *a, **kw: admitted.append(kw["ttl"]) or nullcontext())
        browser = NS(generate_presigned_post=lambda **kw: (sent.append(kw["ExpiresIn"]), {"url": "u", "fields": {}})[1])
        storage = NS(browser=browser, bucket="bucket", sdk=object())
        for left, want in ((timedelta(hours=1), 900), (timedelta(seconds=1), 1), (timedelta(seconds=1) - EDGE, None), (EDGE, None)):
            request = NS(not_after=at + left, staging=NS(key="k"), mime="image/png", size_bytes=5, generation=1)
            del sent[:], admitted[:]
            try:
                descriptor = invoke(storage, request)
            except PrivateTransportError:
                assert want is None, (case.name, at, left)
                continue
            assert sent == [want] == admitted and descriptor.expires_at == at + timedelta(seconds=want), (case.name, at, left)


def authorized(invoke, case, patch):
    from apps.payments.event_payouts import downloads as module
    end, probes = edges(case)
    row = NS(purpose="reimbursement_receipt", state="ready", expired_at=None, legal_hold_reason_code="", legal_hold_until=None, obligation_id=None, owner_member_id=7,
             expires_at=end, scan_status="clean", actual_bytes=5, expected_bytes=5, sha256="x")
    user = NS(pk=1)
    patch.setattr(module, "User", NS(objects=NS(get=lambda pk: user)))
    patch.setattr(module, "get_object_or_404", lambda model, **kw: NS(pk=2) if model is module.Makerspace else row)
    patch.setattr(module, "authorize", lambda request, space: None)
    patch.setattr(module, "assert_write_allowed", lambda pk: None)
    owners = []
    patch.setattr(module, "require_owners", lambda user, space_id, ids: owners.append(ids))  # 898779115: unit-limited payout staff
    for at, readable in zip(probes, (True, False, False), strict=True):
        freeze(patch, at)
        assert (_outcome(lambda: invoke(NS(user=NS(pk=1)), makerspace_id=2, asset_id=3)) == "ok") is readable, (case.name, at)
    freeze(patch, end + DAY)
    held = NS(**{**row.__dict__, "legal_hold_until": end + 9 * DAY})
    patch.setattr(module, "get_object_or_404", lambda model, **kw: NS(pk=2) if model is module.Makerspace else held)
    assert _outcome(lambda: invoke(NS(user=NS(pk=1)), makerspace_id=2, asset_id=3)) == "ok", "a held original stays readable past expiry"
    assert owners and all(ids == [7] for ids in owners), "every read checks the owner of the original"


def authority(invoke, case, patch):
    from apps.accounts import rbac
    from apps.payments.event_payouts import authority as module
    end, probes = edges(case)
    actor = NS(is_active=True, access_status="active", must_change_password=False)
    for name, value in (("is_person", lambda a: True), ("is_platform", lambda a: False), ("claim_context", lambda a: None),
                        ("binding", lambda r: None), ("is_servable", lambda s: True), ("origin_scoped_makerspace_id", lambda r: None),
                        ("full_session", lambda r: True)):
        patch.setattr(module, name, value)
    patch.setattr("apps.accounts.tenant_refusal.has_staff_standing", lambda a, pk: True)
    patch.setattr(rbac, "can", lambda a, action, pk: True)
    exp = int(end.timestamp())
    for at, live in zip(probes, (True, False, False), strict=True):
        freeze(patch, at)
        request = NS(user=actor, auth={"exp": exp})
        assert (_outcome(lambda: invoke(request, NS(pk=1))) == "ok") is live, (case.name, at)


def dashboard(invoke, case, patch):
    from apps.payments.event_payouts.obligation_models import EventPayoutObligation
    end, probes = edges(case)
    for at in probes:
        world = mk_world(case)
        freeze(patch, at)
        for approved, created in ((1, at - 8 * DAY), (10, at - 8 * DAY - EDGE), (100, at - 31 * DAY), (1000, at - 31 * DAY - EDGE)):
            row = fill(EventPayoutObligation, world.ctx, makerspace=world.space, state="open", currency="inr", approved_minor=approved)
            stamp(row, created_at=created)
        sums = invoke(world.space)["currencies"][0]
        assert (sums["ageing_0_7_minor"], sums["ageing_8_30_minor"], sums["ageing_31_plus_minor"]) == (1, 110, 1000), (case.name, at, sums)


_W, _U, _S, _D, _A, _DB = ("payments.event_payouts.attachment_workflow", "payments.event_payouts.attachment_uploads",
                           "payments.event_payouts.attachment_storage", "payments.event_payouts.downloads", "payments.event_payouts.authority",
                           "payments.event_payouts.dashboard")
CASES = {
    key(_W, "expire_locked"): callable_case(key(_W, "expire_locked"), expire),
    key(_W, "close_binding_locked"): callable_case(key(_W, "close_binding_locked"), close_binding),
    key(_W, "discard_locked"): callable_case(key(_W, "discard_locked"), discard),
    key(_U, "presign"): callable_case(key(_U, "presign"), presign),
    key(_S, "FinanceStorage.initialize"): callable_case(key(_S, "FinanceStorage.initialize"), initialize),
    key(_D, "authorized"): callable_case(key(_D, "authorized"), authorized),
    key(_A, "authorize"): callable_case(key(_A, "authorize"), authority),
    key(_DB, "project"): callable_case(key(_DB, "project"), dashboard),
}
DATABASE_CASES = {key(_DB, "project")}


# The registry no longer counts this function; its proof is kept and still runs
# (test_moved_time_rules_de_census_D04).
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/payments/event_payouts/authority.py::authorize",  # the clock is read by require_payout_session
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
