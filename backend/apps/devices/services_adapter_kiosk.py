"""Adapter terminal for the existing self-checkout workflow.
The member session binds the device, key and binding. Issue and return key on single-use evidence IDs.
"""
import secrets
from contextlib import contextmanager

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound

from apps.devices.adapter_access import adapter_device, admit_addressed_binding, locked_report_binding, require_adapters
from apps.devices.adapters.caps.checkout_kiosk import EVIDENCE, ISSUE, RETURN, SCAN, SESSION_START
from apps.devices.adapters.schema import errors
from apps.devices.report_replay import binding_generation, intent_sha256, validation_before_lookup
from apps.devices.services_adapter_access import log_decision, resolve_member
from apps.devices.services_adapter_core import AdapterError, audit_adapter, check, check_storable

KIOSK_SWITCH = "machines.integrations.kiosk"
CHECKOUT_SWITCH = "inventory.self_checkout"
SESSION_SECONDS = 300
KEY = "adapter-kiosk:{}"


def _refusal(exc):
    """Workflow refusals as typed adapter codes (the message is the workflow's own, never a secret)."""
    from apps.hardware_requests import workflow_errors as errs
    mapping = ((errs.InvalidTransition, "tool_state_conflict", 409), (errs.RequesterBlocked, "requester_blocked", 403),
               (errs.DepositRequired, "deposit_required", 409), (errs.EvidenceNotUploaded, "evidence_not_uploaded", 400),
               (errs.RequestValidationError, "checkout_refused", 400), (errs.ReturnValidationError, "return_refused", 400))
    for kind, code, status in mapping:
        if isinstance(exc, kind):
            return AdapterError(code, str(exc)[:200], status_code=status)
    return None


def _space(makerspace_id):
    from apps.makerspaces.guards import require_feature
    return require_feature(makerspace_id, CHECKOUT_SWITCH)


def _denial_code(exc):
    """The workflow's own refusal code for the access log (e.g. ``member_account_required``)."""
    if not hasattr(exc, "get_codes"):  # the presence guard's refusals are plain Exceptions carrying a ``code``
        return str(getattr(exc, "code", None) or "member_restricted")[:48]
    codes = exc.get_codes()
    if isinstance(codes, dict):
        codes = codes.get("code")
    return str(codes or "member_restricted")[:48]


def _admit(makerspace, member):
    """None when the member may use the kiosk, else the refusal; a savepoint keeps the caller's log write alive."""
    from rest_framework.exceptions import APIException

    from apps.accounts.account_kind_guards import require_member_account
    from apps.hardware_requests import guest_lending
    from apps.presence.guard import MemberPresenceRequired, PresenceRequired, WaiverAcceptanceRequired
    try:
        with transaction.atomic():
            require_member_account(member)
            guest_lending.admit_self_checkout(makerspace, member, taking=False)  # taking is re-checked at issue
    except (APIException, MemberPresenceRequired, WaiverAcceptanceRequired, PresenceRequired) as exc:
        return exc
    return None


def start(principal, body):
    """Authenticate a member at the device; returns a session id valid for five minutes (or a typed denial).

    Every attempt is logged, including a member the workflow refuses (L-A7): that refusal is raised only AFTER the
    access-log and audit rows are committed, so it can no longer roll them back.
    """
    check(SESSION_START, body, label="kiosk session")
    now = timezone.now()
    refused = None
    with transaction.atomic():
        device = adapter_device(principal, lock=True, child=KIOSK_SWITCH)
        binding = admit_addressed_binding(device, "checkout.kiosk", body, SESSION_START, label="kiosk session")
        makerspace = _space(device.makerspace_id)
        member, reason = resolve_member(device.makerspace, body["credential"], now, binding=binding)
        if member is not None:
            refused = _admit(makerspace, member)
            reason = _denial_code(refused) if refused is not None else "ok"
        log_decision(device, binding, body["credential"]["type"], member, reason, now)
        if member is None:
            return {"allowed": False, "decision": "denied", "reason": reason}
        if refused is None:
            sid = secrets.token_hex(16)
            cache.set(KEY.format(sid), {
                "device_id": str(device.pk), "key_version": device.key_version, "binding_id": str(binding.pk),
                "binding_generation": binding_generation(binding, device.key_version),
                "makerspace_id": device.makerspace_id, "user_id": member.pk}, SESSION_SECONDS)
            audit_adapter(device.makerspace, device, "devices.adapter_kiosk_started",
                          meta={"binding_id": str(binding.pk), "member_id": member.pk})
    if refused is not None:
        raise refused
    return {"allowed": True, "decision": "allowed", "session_id": sid, "expires_in": SESSION_SECONDS,
            "member": {"display_name": member.display_name}}


@contextmanager
def _session(principal, sid, *, handover=False):
    """(device, member, makerspace) of a live session bound to THIS device and key, else 404 (expired or foreign)."""
    require_adapters(principal.makerspace_id, KIOSK_SWITCH)
    check_storable({}, {"sid": sid}, label="path")
    from apps.accounts.models import User
    with transaction.atomic():
        # Issue and return acquire FOR UPDATE on the tenant in the core workflow.
        device = adapter_device(principal, lock=True, mapped_write=True, child=KIOSK_SWITCH, tenant_no_key=not handover)
        data = cache.get(KEY.format(sid)) if len(sid) <= 32 else None
        if (not data or data["device_id"] != str(device.pk) or data["key_version"] != device.key_version
                or data["makerspace_id"] != device.makerspace_id):
            raise NotFound()
        # Users come before machines in the lock order: lock the member first, refuse only after the binding is proven.
        member = User.objects.select_for_update(no_key=True).filter(
            pk=data["user_id"], is_active=True, access_status="active").first()
        binding = locked_report_binding(device, "checkout.kiosk", binding_id=data["binding_id"])
        generation = data.get("binding_generation")
        if generation is not None and generation != binding_generation(binding, device.key_version):
            raise NotFound()
        if member is None:
            cache.delete(KEY.format(sid))
            raise NotFound()
        yield device, member, _space(device.makerspace_id)


def end(principal, sid):
    with _session(principal, sid) as (device, member, _space_row):
        cache.delete(KEY.format(sid))
        audit_adapter(device.makerspace, device, "devices.adapter_kiosk_ended", meta={"member_id": member.pk})
        return {"ended": True}


def scan(principal, sid, body):
    """What may be done with a scanned tool: ``checkout``, ``return`` (this member's loan) or why not."""
    check(SCAN, body, label="kiosk scan")
    from apps.boxes.access import inventory_qr_codes
    from apps.boxes.api_views_eligibility import _qr_checkout_eligible
    from apps.boxes.models import QrCode
    from apps.boxes.qr_lookup import scanned_q
    from apps.hardware_requests.models import PublicToolLoan
    with _session(principal, sid) as (device, member, makerspace):
        qr = inventory_qr_codes(QrCode.objects.all()).filter(
            scanned_q(body["qr_payload"]), makerspace=makerspace, status=QrCode.Status.ACTIVE).first()
        if qr is None:
            return {"action": "unknown"}
        loan = PublicToolLoan.objects.filter(makerspace=makerspace, status=PublicToolLoan.Status.CHECKED_OUT).filter(
            Q(qr_code=qr) | Q(qr_ids__contains=[qr.id])).first()
        if loan is not None:
            mine = loan.requester_id == member.pk
            return {"action": "return" if mine else "checked_out_by_other", "indicated": mine and _indicate(makerspace, qr)}
        eligible = _qr_checkout_eligible(qr, require_public=True)
        return {"action": "checkout" if eligible else "ineligible", "indicated": eligible and _indicate(makerspace, qr)}


def _indicate(makerspace, qr):
    """Queue ``locate.indicate`` on a bound pointer with a calibrated pose for the scanned tool. Fail-safe, staff data
    (poses, locations) stays on the server: the kiosk is only told whether a shelf was lit."""
    import logging
    from apps.boxes.models import QrCode
    from apps.devices.models import AdapterPose
    from apps.inventory.models import InventoryAsset, InventoryProduct
    try:
        keys = []
        if qr.target_type == QrCode.TargetType.BOX:
            keys.append(("box", str(qr.target_id)))
        else:
            product_id = qr.target_id
            if qr.target_type == QrCode.TargetType.ASSET:
                product_id = InventoryAsset.objects.filter(pk=qr.target_id, makerspace=makerspace).values_list(
                    "product_id", flat=True).first()
            product = InventoryProduct.objects.filter(pk=product_id, makerspace=makerspace).first()
            if product is not None:
                keys.append(("item", str(product.pk)))
                if product.storage_location:
                    keys.append(("storage_location", product.storage_location))
        for target_type, target_id in keys:
            pose = AdapterPose.objects.select_related("binding__device").filter(
                makerspace=makerspace, target_type=target_type, target_id=target_id, binding__enabled=True,
                binding__device__status="active", binding__capabilities__contains=["locate.indicate"]).first()
            if pose is None:
                continue
            from apps.devices.services_shelf_pointer import point_at
            point_at(makerspace, pose, actor=None, duration_seconds=15, action="devices.adapter_indicated")
            return True
    except Exception:  # noqa: BLE001 - lighting a shelf must never fail a checkout step
        logging.getLogger(__name__).warning("kiosk indicate failed", exc_info=True)
    return False


def evidence(principal, sid, body):
    """A presigned STAGING upload for the photo. The device PUTs the bytes itself, then sends ``evidence_id``."""
    check(EVIDENCE, body, label="kiosk evidence")
    from apps.hardware_requests import guest_lending
    from apps.hardware_requests import self_checkout_contact as contact_flow
    with _session(principal, sid) as (device, member, makerspace):
        from apps.maker_formats import normalise_declared_mime
        content_type = normalise_declared_mime(body["content_type"])
        if content_type not in settings.EVIDENCE_ALLOWED_MIME:  # a typed 400, like artifacts (errors.md)
            raise AdapterError("content_type_not_allowed", "That content type is not allowed for evidence photos.")
        cap = settings.EVIDENCE_MAX_BYTES  # the presign's own content-length range; refuse early, not at the PUT
        if body.get("size_bytes", 0) > cap:
            raise AdapterError("artifact_too_large", "The photo is larger than this deployment allows.", status_code=413,
                               max_bytes=cap)
        guest_lending.admit_self_checkout(makerspace, member, taking=body["evidence_type"] == "issue")
        response = contact_flow.issue_upload(makerspace, {**body, "content_type": content_type}, uploader=member, actor=member)
        if response.status_code != 201:
            raise AdapterError("storage_unavailable", "Evidence storage is unavailable; retry.", status_code=503)
        return dict(response.data)


def issue(principal, sid, body):
    from apps.hardware_requests import self_checkout_workflow
    return _handover(
        principal, sid, body, taking=True,
        apply=lambda space, member: self_checkout_workflow.checkout_tool(
            space, member, body["qr_payload"], evidence_id=body["evidence_id"], remark="", kit_checklist=[]),
    )


def return_(principal, sid, body):
    from apps.hardware_requests import self_checkout_workflow
    return _handover(
        principal, sid, body, taking=False,
        apply=lambda space, member: self_checkout_workflow.return_tool(
            space, member, body["qr_payload"], evidence_id=body["evidence_id"], remark=body["remark"],
            kit_checklist=[]),
    )


def _handover(principal, sid, body, *, taking, apply):
    schema, label = (ISSUE, "kiosk issue") if taking else (RETURN, "kiosk return")
    check_storable(schema, body, label=label)
    from apps.evidence.models import EvidencePhoto
    from apps.hardware_requests.direct_loan_returns import validate_evidence_upload
    from apps.hardware_requests.guest_lending import admit_kiosk_issue
    from apps.hardware_requests.self_checkout_evidence import _public_evidence
    from apps.hardware_requests.self_checkout_returns import validate_return_remark
    try:
        with validation_before_lookup(lambda: check(schema, body, label=label),
                                      validate_on_surface_off=True) as require_valid, \
                _session(principal, sid, handover=True) as (device, member, makerspace):
            if errors(schema["properties"]["evidence_id"], body.get("evidence_id") if isinstance(body, dict) else None):
                require_valid()
            scope = {"session_sha256": intent_sha256(sid), "evidence_id": body["evidence_id"]}
            intent = intent_sha256([sid, label, body])
            replay = _handover_receipt(device, member, makerspace, scope, intent)
            if replay is not None:
                return replay
            require_valid()
            if taking:
                admit_kiosk_issue(makerspace, member)
            else:
                validate_return_remark(body["remark"])
            kind = EvidencePhoto.EvidenceType.ISSUE if taking else EvidencePhoto.EvidenceType.RETURN
            photo = _public_evidence(makerspace, member, body["evidence_id"], kind)
        # Promote outside the tenant lock. Recheck admission and the receipt before attaching.
        validate_evidence_upload(photo, label="Issue" if taking else "Return")
        with _session(principal, sid) as (device, member, makerspace):
            replay = _handover_receipt(device, member, makerspace, scope, intent)
            if replay is not None:
                return replay
            if taking:
                admit_kiosk_issue(makerspace, member)
            loan = apply(makerspace, member)
            audit_adapter(makerspace, device, "devices.adapter_kiosk_handover", target=loan.request, meta={
                **scope, "intent_sha256": intent, "status": loan.status})
            return {"status": loan.status, "public_token": str(loan.request.public_token)}
    except Exception as exc:  # noqa: BLE001
        typed = _refusal(exc)
        if typed is None:
            raise
        raise typed from exc


def _handover_receipt(device, member, makerspace, scope, intent):
    from apps.audit.models import AuditLog
    from apps.hardware_requests.guest_lending import admit_kiosk_issue
    from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
    receipt = AuditLog.objects.filter(
        makerspace_id=device.makerspace_id, target_type=HardwareRequest._meta.label_lower,
        actor__isnull=True, action="devices.adapter_kiosk_handover", meta__device_id=str(device.pk),
        meta__session_sha256=scope["session_sha256"], meta__evidence_id=scope["evidence_id"],
    ).first()
    if receipt is None:
        return None
    request = HardwareRequest.objects.filter(pk=receipt.target_id, makerspace=makerspace, requester=member).first()
    if request is None:
        raise NotFound()
    if receipt.meta["status"] == PublicToolLoan.Status.CHECKED_OUT:
        admit_kiosk_issue(makerspace, member, request=request)
    if receipt.meta["intent_sha256"] != intent:
        raise AdapterError("operation_conflict", gettext("This operation ID was already used."), status_code=409)
    return {"status": receipt.meta["status"], "public_token": str(request.public_token)}
