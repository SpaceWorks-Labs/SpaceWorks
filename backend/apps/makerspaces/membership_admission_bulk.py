"""Bulk approve / reject on the join-request queue (X11).

Behind `membership.admission_tools`, `manage_members` in the request's space. Each request
goes through the SAME single-request services (`approve_request`, `revoke_request`), one
transaction each, so one refused request (expired, already decided, missing vouches)
never blocks or rolls back the others. The outcome per request is returned, and one
`membership.bulk_decided` summary row is audited next to each request's own entries.
"""
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext
from rest_framework.exceptions import APIException, PermissionDenied

from apps.accounts import rbac
from apps.audit import services as audit
from apps.core.closing_receipt import closing_receipt
from apps.core.lock_order import lock_makerspace
from apps.makerspaces.member_unit_scope import narrow_by_unit_lookup, require_request_in_scope
from apps.makerspaces.membership_admission_settings import AdmissionError
from apps.makerspaces.membership_features import require_membership_feature
from apps.makerspaces.models import MembershipRequest

MAX_BULK = 100


def _code(exc):
    if isinstance(exc, Http404):
        return "not_found"
    detail = getattr(exc, "detail", None)
    if isinstance(detail, dict) and detail.get("code"):
        return str(detail["code"])
    return getattr(exc, "default_code", "refused")


def _detail(exc):
    """The plain sentence the refusal carries, for the person deciding."""
    detail = getattr(exc, "detail", None)
    if isinstance(detail, dict):
        detail = detail.get("detail") or next(iter(detail.values()), "")
    if isinstance(detail, list):
        detail = detail[0] if detail else ""
    return str(detail or "")


def bulk_decide(actor, makerspace, request_ids, *, decision, role=None, reason=""):
    from apps.makerspaces.membership_admission import OPEN_STATES, approve_request
    from apps.makerspaces.membership_revocation import revoke_request
    require_membership_feature(makerspace, "admission_tools")
    action = rbac.Action.MANAGE_MEMBERS
    if not rbac.can(actor, action, makerspace.pk):
        raise PermissionDenied()
    ids = list(dict.fromkeys(int(value) for value in request_ids))[:MAX_BULK]
    # Parity O-B1/O-B2: a unit-scoped lead's out-of-scope requests do not exist for them (reported `not_found`).
    visible = narrow_by_unit_lookup(MembershipRequest.objects.filter(makerspace=makerspace, pk__in=ids), actor,
                                    makerspace.pk, "unit_choice__unit__path", action)
    visible_ids = set(visible.values_list("pk", flat=True))
    results = []
    for request_id in ids:
        if request_id not in visible_ids:
            results.append({"id": request_id, "ok": False, "code": "not_found"})
            continue
        try:
            with transaction.atomic():
                space = lock_makerspace(makerspace.pk, role="write")
                require_membership_feature(space, "admission_tools")
                row = get_object_or_404(MembershipRequest.objects.select_for_update(), pk=request_id, makerspace=space)
                if decision == "approve":
                    approve_request(actor, row, role)
                else:
                    require_request_in_scope(actor, row, action)
                    if row.state not in OPEN_STATES:
                        raise AdmissionError("membership_request_terminal", gettext("This application is no longer open."))
                    revoke_request(actor, row, reason)
            results.append({"id": request_id, "ok": True, "code": ""})
        except (APIException, Http404) as exc:
            results.append({"id": request_id, "ok": False, "code": _code(exc), "detail": _detail(exc)})
    _record_summary(actor, makerspace, decision, results)
    return results


def _record_summary(actor, makerspace, decision, results):
    done = [item["id"] for item in results if item["ok"]]
    with closing_receipt(makerspace.pk) as receipt:
        audit.record(actor, "membership.bulk_decided", makerspace=receipt.space, target=makerspace,
                     meta={"decision": decision, "request_ids": done,
                           "refused": len(results) - len(done)})
