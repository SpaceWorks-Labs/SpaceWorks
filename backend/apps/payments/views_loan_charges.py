"""A loan's charges, its fee waivers, and damage/lost charges (lane L15, A5/A14).

Authority is `return_request` in the loan's space (the loan-charge subject action);
finance staff and issuers may read. Waivers need `loans.fee_waivers`; damage/lost
charges need `charges.pricing`. Waiving never reverses a paid charge: it opens a staff-
approved refund case instead. A role limited to one unit charges, waives and revokes only for a
borrower in that unit (404 otherwise, decision 2242); reading stays with the loan's area role (963).
"""

from django.http import Http404
from django.utils.translation import gettext
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.makerspaces.platform import feature_enabled
from apps.openapi_errors import errors
from apps.payments.models_pricing_rules import LoanFeeWaiver
from apps.payments.pricing.errors import ChargesOff, PricingDisabled
from apps.payments.pricing.loan_charges_payload import charge_row, loan_charges_payload
from apps.payments.pricing.serializers_rules import (
    LoanAccountabilityChargeResultSerializer, LoanAccountabilityChargeSerializer, LoanChargesSerializer, LoanFeeWaiverCreateSerializer,
    LoanFeeWaiverResultSerializer, LoanFeeWaiverRevokeSerializer, LoanFeeWaiverSerializer,
)

TAGS = ["Pricing"]
READ_ACTIONS = (rbac.Action.RETURN_REQUEST, rbac.Action.ISSUE_REQUEST, rbac.Action.VIEW_FINANCE)


def _request(actor, makerspace_id, request_id, *actions, before=None):
    """The loan for ANY-of `actions`: 404 without standing in its space, exactly 403 with standing but none (593(1)).

    `before(loan)` runs on the 403 path only, so the surface's own switch (fee waivers, charges.pricing) still answers
    its 404 ahead of the refusal (448, 673).
    """
    from apps.admin_api.permissions import deny_local
    from apps.makerspaces.member_unit_scope import require_user_in_scope
    from apps.hardware_requests.models import HardwareRequest

    loan = HardwareRequest.objects.select_related("makerspace").filter(makerspace_id=makerspace_id, pk=request_id).first()
    if loan is None:
        raise Http404
    if not any(rbac.can(actor, action, loan.makerspace_id) for action in (actions or READ_ACTIONS)):
        deny_local(actor, loan.makerspace_id, before=(lambda _pk: before(loan)) if before else None)
    elif not actions and not any(rbac.can(actor, action, loan.makerspace_id) for action in READ_ACTIONS[:2]):
        # A finance-only reader limited to a unit reads only that unit's borrowers (decision 2297).
        require_user_in_scope(actor, loan.makerspace_id, loan.requester_id, rbac.Action.VIEW_FINANCE)
    return loan


def _money_request(actor, makerspace_id, request_id, before):
    """The loan to write money on: a borrower outside the actor's unit reads like a missing loan."""
    from apps.makerspaces.member_unit_scope import require_user_in_scope

    loan = _request(actor, makerspace_id, request_id, rbac.Action.RETURN_REQUEST, before=before)
    require_user_in_scope(actor, loan.makerspace_id, loan.requester_id, rbac.Action.RETURN_REQUEST)
    return loan


def _all_charge_switches(loan):
    if not feature_enabled(loan.makerspace, "charges.pricing"):
        raise PricingDisabled()
    from apps.hardware_requests.loan_charges_common import loans_enabled
    if not loans_enabled(loan.makerspace):
        raise ChargesOff("loans")


def _waivers_on(loan):
    if not feature_enabled(loan.makerspace, "loans.fee_waivers"):
        raise PricingDisabled(gettext("Loan fee waivers are switched off for this space."))


class LoanChargesView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="A loan's charges, fee waivers and damage/lost rows",
                   description="return_request, issue_request or view_finance in the loan's space. Each "
                               "damage/lost row carries the suggested charge and whether its return photo exists.",
                   responses={200: LoanChargesSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id, request_id):
        loan = _request(request.user, makerspace_id, request_id)
        return Response(LoanChargesSerializer(loan_charges_payload(loan, request.user),
                                              context={"request": request}).data)


class LoanFeeWaiverView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="List a loan's fee waivers (and revocations)",
                   responses={200: LoanFeeWaiverSerializer(many=True), **errors(401, 403, 404)})
    def get(self, request, makerspace_id, request_id):
        loan = _request(request.user, makerspace_id, request_id, before=_waivers_on)
        _waivers_on(loan)
        rows = LoanFeeWaiver.objects.filter(request=loan).select_related("created_by")
        return Response(LoanFeeWaiverSerializer(rows, many=True, context={"request": request}).data)

    @extend_schema(tags=TAGS, summary="Waive a loan's fees (all, or the named ones), with a reason",
                   description="return_request. Pending charges become waived; a charge already paid opens a "
                               "refund case for staff approval (no money moves). The deposit is never waived. "
                               "Charges raised later resolve to 0. 400 `waiver_reason_required`; 409 "
                               "`waiver_exists` when a named fee is already waived.",
                   request=LoanFeeWaiverCreateSerializer,
                   responses={201: LoanFeeWaiverResultSerializer, **errors(400, 401, 403, 404, 409, 423)})
    def post(self, request, makerspace_id, request_id):
        from apps.payments.pricing.waivers import waive_loan

        loan = _money_request(request.user, makerspace_id, request_id, _waivers_on)
        _waivers_on(loan)
        body = LoanFeeWaiverCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        result = waive_loan(loan, request.user, components=body.validated_data.get("components") or (),
                            reason=body.validated_data["reason"])
        return Response(LoanFeeWaiverResultSerializer(result, context={"request": request}).data, status=201)


class LoanFeeWaiverRevokeView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Revoke a loan fee waiver, with a reason",
                   description="return_request. Affects only charges not yet raised; nothing already waived "
                               "or refunded is reopened. Written as a new append-only row.",
                   request=LoanFeeWaiverRevokeSerializer,
                   responses={201: LoanFeeWaiverSerializer, **errors(400, 401, 403, 404, 409, 423)})
    def post(self, request, makerspace_id, request_id, waiver_id):
        from apps.payments.pricing.waivers import revoke_waiver

        loan = _money_request(request.user, makerspace_id, request_id, _waivers_on)
        _waivers_on(loan)
        waiver = get_object_or_404(LoanFeeWaiver, pk=waiver_id, request=loan, revokes__isnull=True)
        body = LoanFeeWaiverRevokeSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        revocation = revoke_waiver(waiver, request.user, reason=body.validated_data["reason"])
        return Response(LoanFeeWaiverSerializer(revocation, context={"request": request}).data, status=201)


class AccountabilityChargeView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Charge for a damaged or lost item (staff-set amount)",
                   description="return_request (handover roles included). One charge per damage/lost row; a "
                               "second is 409 `charge_exists`. An amount above 0 needs the return photo that "
                               "recorded the item (409 `return_photo_required`). 0 means no charge. A waived "
                               "loan raises nothing. 404 `charges_off` when loan charges are not tracked "
                               "(charges.enabled or charges.loans off).",
                   request=LoanAccountabilityChargeSerializer,
                   responses={200: LoanAccountabilityChargeResultSerializer, **errors(400, 401, 403, 404, 409, 423)})
    def post(self, request, makerspace_id, request_id, accountability_id):
        from apps.hardware_requests.loan_payments import charge_accountability
        from apps.hardware_requests.models import RequesterAccountability

        loan = _money_request(request.user, makerspace_id, request_id, _all_charge_switches)
        _all_charge_switches(loan)
        row = get_object_or_404(RequesterAccountability.objects.select_related("request_item__product", "makerspace"),
                                pk=accountability_id, request=loan)
        body = LoanAccountabilityChargeSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        payment = charge_accountability(row, request.user, amount=body.validated_data["amount"],
                                        note=body.validated_data.get("note", ""))
        reason = None if payment is not None else ("no_charge" if body.validated_data["amount"] <= 0 else "waived")
        return Response(LoanAccountabilityChargeResultSerializer(
            {"charge": charge_row(payment) if payment else None, "free_reason": reason}).data)
