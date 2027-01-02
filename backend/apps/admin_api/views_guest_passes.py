"""Decision 223: the staff guest-pass desk (roster, issue, desk sale, waiver at the desk, revoke).

Authority is `manage_members` in the pass's makerspace (the resolver 404s a space the actor
cannot see and 403s one they cannot manage). Decision 217 keeps staff-adjacent authority with the
Space Manager, so there is no new action; a handover desk that needs to issue passes can be given
`manage_members` through a custom role. Every route answers 404 while `membership.guest_passes`
(or `membership.day_passes` for the sale) is off, and every write is audited by the service.
"""
from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.models import User
from apps.accounts.staff_identity import person_q
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.views_guest_invitations import invited
from apps.core.ascii_int import ascii_int
from apps.admin_api.views_membership_l4_common import staff_space
from apps.admin_api.views_roles import ERRORS
from apps.makerspaces import guest_pass_day, guest_pass_issue, guest_pass_lifecycle, guest_pass_scope
from apps.makerspaces.guest_pass_invites import known_to_staff
from apps.makerspaces.member_unit_scope import is_narrowed, narrow_user_queryset
from apps.makerspaces.models import DayPassProduct, GuestPass
from apps.makerspaces.person_by_email import person_by_email
from apps.makerspaces.serializers_guest_invites import StaffInvitedSerializer
from apps.makerspaces.serializers_guest_passes import (
    DeskSaleSerializer, PurchaseResultSerializer, RevokeInputSerializer, StaffIssueSerializer, StaffPassSerializer,
)
from apps.payments.money import minor_unit_exponent
from django.utils.translation import gettext

TAG = "Admin guest passes"
MEMBERS = rbac.Action.MANAGE_MEMBERS


class _Pager(PageNumberPagination):
    page_size = 24


def _resolve_user(actor, data, space):
    """The person staff named, or None for an e-mail address to invite (decision 2292b).

    Only someone already tied to THIS space (a pass or a membership row here) is found, by id or by e-mail. A pass a
    member's invitation made is no tie until the guest takes part (decision 2335): staff who are members themselves
    could invite an address and read from 201 or 202 whether it has an account. The
    lookup never reaches further: a name, an id or a different answer would tell staff who has an account elsewhere.
    """
    users = User.objects.filter(person_q(), is_active=True, retired_at__isnull=True, merged_into__isnull=True)
    users = narrow_user_queryset(users, actor, space.pk, "pk", MEMBERS)  # 963: out of scope = no such account
    holders = known_to_staff(GuestPass.objects.filter(makerspace=space)).order_by().values("holder_id")
    tied = users.filter(Q(pk__in=holders) | Q(makerspace_memberships__makerspace=space)).distinct()
    if data.get("holder_id"):
        user = tied.filter(pk=data["holder_id"]).first()
    else:
        user = person_by_email(tied, data["holder_email"], field="holder_email")
    # A guest is in no unit: staff limited to one may neither find nor invite them.
    if user is None and (data.get("holder_id") or is_narrowed(actor, space.pk, MEMBERS)):
        raise NotFound(gettext("No account matches that person."))
    return user


def _passes(actor, space):
    """The passes staff may know of whose holder is inside the actor's unit scope (a guest is in no unit)."""
    return guest_pass_scope.with_known_holder(known_to_staff(GuestPass.objects.filter(makerspace=space)), actor, space.pk)


def _row(actor, space, pass_id):
    return get_object_or_404(
        _passes(actor, space).select_related("holder", "sponsor", "product", "makerspace"), pk=pass_id)


class GuestPassListView(APIView):
    permission_classes = [IsActiveStaff]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "member_card_resolve"  # m17: people lookups share the card-resolve budget
    pagination_class = _Pager

    @extend_schema(tags=[TAG], summary="List a space's guest passes",
                   description="Requires manage_members and membership.guest_passes. Filter by `status` "
                               "(issued, active, expired, revoked, converted) and `kind` (event, sponsored, day).",
                   parameters=[OpenApiParameter("status", str), OpenApiParameter("kind", str),
                               # Decision 242 (PE5): sponsor, holder, search and per-event filters.
                               OpenApiParameter("sponsor", int), OpenApiParameter("holder", int),
                               OpenApiParameter("q", str, description="Holder or sponsor username."),
                               OpenApiParameter("event", int, description="Passes issued for this event."),
                               # DEEP-UX-3: one pass, the stable link from the member 360 and the Requests hub.
                               OpenApiParameter("id", int, description="Select one pass within this space.")],
                   responses={200: StaffPassSerializer(many=True), **ERRORS})
    def get(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, "guest_passes")
        rows = _passes(request.user, space).select_related("holder", "sponsor", "product")
        for field, allowed in (("status", GuestPass.Status.values), ("kind", GuestPass.Kind.values)):
            value = request.query_params.get(field)
            if value in allowed:
                rows = rows.filter(**{field: value})
        params = request.query_params
        for field, lookup in (("sponsor", "sponsor_id"), ("holder", "holder_id")):
            if (number := ascii_int(params.get(field))) is not None:
                rows = rows.filter(**{lookup: number})
        if (number := ascii_int(params.get("id"))) is not None:
            rows = rows.filter(pk=number)
        if (number := ascii_int(params.get("event"))) is not None:
            rows = rows.filter(operation_id__startswith=f"event-{number}-reg-")
        if term := (params.get("q") or "").strip():
            rows = rows.filter(Q(holder__username__icontains=term) | Q(sponsor__username__icontains=term))
        pager = self.pagination_class()
        return pager.get_paginated_response(
            StaffPassSerializer(pager.paginate_queryset(rows, request), many=True).data)

    @extend_schema(tags=[TAG], summary="Issue a guest pass",
                   description="Free pass for someone already tied to this space, for today or a later local day. An "
                               "e-mail address nobody here uses is invited instead: 202, the same with and "
                               "without an account. Naming a "
                               "`sponsor_id` makes it a sponsored pass (the sponsor must be an active member). "
                               "Staff are not held to the sponsor tenure, presence or guest limit. Audited. "
                               "409 operation_id_reused if the same ID names different issuing details.",
                   request=StaffIssueSerializer, responses={201: StaffPassSerializer, 202: StaffInvitedSerializer, **ERRORS})
    def post(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, "guest_passes")
        data = StaffIssueSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        # A sponsor is someone with a membership row HERE: a bare platform id must not reveal (404 vs refusal)
        # whether an account exists in another tenant.
        sponsors = narrow_user_queryset(User.objects.filter(makerspace_memberships__makerspace=space),
                                        request.user, space.pk, "pk", MEMBERS)
        sponsor = (get_object_or_404(sponsors.distinct(), pk=values["sponsor_id"])
                   if "sponsor_id" in values else None)
        holder = _resolve_user(request.user, values, space)
        if holder is None:
            return invited(request.user, space, values["holder_email"], day=values.get("day"), sponsor=sponsor)
        row, created = guest_pass_issue.issue_staff_pass(
            request.user, space, holder, day=values.get("day"), sponsor=sponsor, operation_id=values.get("operation_id"))
        return Response(StaffPassSerializer(_row(request.user, space, row.pk)).data,
                        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class GuestPassRevokeView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Revoke a guest pass",
                   description="Requires manage_members. A paid day pass opens a refund case; a pending charge "
                               "is cancelled. Audited.",
                   request=RevokeInputSerializer, responses={200: StaffPassSerializer, **ERRORS})
    def post(self, request, makerspace_id, pass_id):
        space = staff_space(request.user, makerspace_id, "guest_passes")
        data = RevokeInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        guest_pass_lifecycle.revoke_pass(request.user, _row(request.user, space, pass_id), data.validated_data["reason"])
        return Response(StaffPassSerializer(_row(request.user, space, pass_id)).data)


class GuestPassDeskWaiverView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Stamp the waiver at the desk",
                   description="Records that the holder accepted the active waiver in person. Requires "
                               "manage_members. The audit entry holds the version, never the waiver text.",
                   request=None, responses={200: StaffPassSerializer, **ERRORS})
    def post(self, request, makerspace_id, pass_id):
        space = staff_space(request.user, makerspace_id, "guest_passes")
        guest_pass_lifecycle.stamp_waiver(request.user, _row(request.user, space, pass_id), at_desk=True)
        return Response(StaffPassSerializer(_row(request.user, space, pass_id)).data)


class GuestPassDeskSaleView(APIView):
    permission_classes = [IsActiveStaff]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "member_card_resolve"  # holder_email is a people lookup: same budget as the roster

    @extend_schema(tags=[TAG], summary="Sell a day pass at the desk",
                   description="Requires manage_members and membership.day_passes. A priced pass records the "
                               "amount owed; settle it through the normal payment reconciliation (cash receipt). "
                               "The pass unlocks once the charge is paid or waived. An e-mail address "
                               "nobody here uses is offered the pass instead (202): they accept the price themselves. "
                               "409 operation_id_reused if the day, holder, product or actor changed.",
                   request=DeskSaleSerializer, responses={201: PurchaseResultSerializer, 202: StaffInvitedSerializer, **ERRORS})
    def post(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, "day_passes")
        data = DeskSaleSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        product = get_object_or_404(DayPassProduct, pk=values["product_id"], makerspace=space)
        holder = _resolve_user(request.user, values, space)
        if holder is None:
            return invited(request.user, space, values["holder_email"], day=values.get("day"), product=product)
        row, payment = guest_pass_day.sell_day_pass(
            request.user, space, holder, product, day=values.get("day"), operation_id=values.get("operation_id"))
        return Response(PurchaseResultSerializer({
            "pass_id": row.pk, "status": row.status, "payment_id": payment.pk if payment else None,
            "payment_status": payment.status if payment else None,
            "amount": format(payment.amount, f".{minor_unit_exponent(payment.currency)}f") if payment else "0",
            "currency": payment.currency if payment else product.currency}).data, status=status.HTTP_201_CREATED)
