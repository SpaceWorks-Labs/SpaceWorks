"""Decision 223: the guest's, the sponsoring member's and the public's guest-pass routes.

* Holder: `my passes`, accept the waiver, buy a day pass.
* Sponsor member: bring a guest, take an invitation back by address, see my guests, revoke one.
* Public: the day-pass products on sale (anonymous read).

Every route answers 404 when `membership` or the relevant `membership.*` switch is off
(#95). The sponsor route deliberately answers the SAME 202 whether or not the e-mail has an
account, so it cannot be used to discover who has one: the account is looked up later, by the worker. A guest shows in "my guests" only once they take part.
"""
from django.utils.translation import gettext_lazy
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, PolymorphicProxySerializer, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.account_kind_guards import require_member_account
from apps.accounts.schemas_self_service import ACCOUNT_ERRORS as ERRORS, AccountFailureSerializer
from apps.constants import PRIVATE_NO_STORE
from apps.makerspaces import guest_pass_day, guest_pass_issue, guest_pass_lifecycle, guest_pass_sponsoring
from apps.makerspaces.guest_pass_invites import open_invites
from apps.makerspaces.guest_pass_queries import visit_summary
from apps.makerspaces.membership_features import membership_feature_on, require_membership_feature
from apps.makerspaces.models import DayPassProduct, GuestPass
from apps.makerspaces.serializers_guest_passes import (
    HolderPassListSerializer, HolderPassSerializer, MemberDayPassSerializer, PublicDayPassSerializer, PurchaseResultSerializer,
    PurchaseSerializer, RevokeInputSerializer, SponsorGuestPageSerializer, SponsorGuestSerializer,
    SponsorInputSerializer, SponsorInviteSerializer, SponsorResultSerializer, SponsorWithdrawSerializer, WaiverAcceptSerializer, WaiverChangedSerializer,
)
from apps.makerspaces.servability import servable_queryset
from apps.makerspaces.space_relation import hide_from_strangers
from apps.makerspaces.throttles import SponsorGuestInviteThrottle
from apps.payments.money import minor_unit_exponent
from apps.tenant_migration import late_write_gate

MEMBER_TAG, PUBLIC_TAG = "Member guest passes", "Public guest passes"
_GENERIC = gettext_lazy("If that e-mail belongs to an account, the guest has been given a pass for today.")
_TAKEN_BACK = gettext_lazy("The invitation is taken back. A guest who has already checked in keeps their pass.")
_PAGE = OpenApiParameter("page", int, OpenApiParameter.QUERY, description="Page number (24 rows a page).")


class _MemberListPagination(PageNumberPagination):
    """The standard `{count, next, previous, results}` page, 24 rows (decision 2094, line-web-02-r3 F9)."""
    page_size = 24


def _space(user, makerspace_id, feature="guest_passes", *, write=None):
    space = servable_queryset().filter(pk=makerspace_id).first()
    # A space that sells day passes says so on its public page, so buying one there hides nothing.
    offered = feature == "day_passes" and space is not None and (
        membership_feature_on(space, "guest_passes") and membership_feature_on(space, "day_passes"))
    if not offered:
        hide_from_strangers(user, makerspace_id)
    if write is not None:
        late_write_gate.enter_for_a_tied_platform_account(write, makerspace_id)
    require_member_account(user)
    if not user.is_active or user.access_status != "active":
        raise PermissionDenied()
    if write is not None:
        late_write_gate.enter(write)
    if space is None:
        raise NotFound()
    return require_membership_feature(space, feature)


def _own_pass(user, space, pass_id):
    return get_object_or_404(GuestPass.objects.select_related("makerspace", "product", "sponsor"),
                             pk=pass_id, makerspace=space, holder=user)


class MyGuestPassesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[MEMBER_TAG], summary="Your guest passes at this space",
                   description="Your own passes (never anyone else's), what each allows, whether the waiver "
                               "is still to accept, and the 30-day visit count behind the join prompt. "
                               "Newest first, 24 a page: `{count, next, previous, results}`; `passes` repeats "
                               "`results` for older clients. `code` is what the desk scans or types to check a usable pass; "
                               "it is empty on every other pass. Needs membership.guest_passes.",
                   parameters=[_PAGE], responses={200: HolderPassListSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        rows = GuestPass.objects.filter(makerspace=space, holder=request.user).select_related(
            "makerspace", "product", "sponsor").order_by("-valid_from", "-pk")
        paginator = _MemberListPagination()
        page = list(paginator.paginate_queryset(rows, request, view=self))
        summary = visit_summary(request.user, space)
        return Response(HolderPassListSerializer({
            "count": paginator.page.paginator.count, "next": paginator.get_next_link(),
            "previous": paginator.get_previous_link(), "results": page, "passes": page,
            **{key: summary[key] for key in ("visits_30d", "join_threshold", "should_prompt_join")}}).data,
            headers={"Cache-Control": PRIVATE_NO_STORE})


class MyGuestPassWaiverView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[MEMBER_TAG], summary="Accept the current waiver on your pass",
                   description="Records acceptance of the active waiver. Needs `accepted: true`. Audited. "
                               "`version` is the waiver the person read: when a newer one is active, nothing is "
                               "stamped and 409 `waiver_changed` returns the current waiver.",
                   request=WaiverAcceptSerializer, responses={200: HolderPassSerializer, **ERRORS,
                       409: OpenApiResponse(response=WaiverChangedSerializer,
                           description="waiver_changed: the waiver changed since it was read; `waiver` is the new one.")})
    def post(self, request, makerspace_id, pass_id):
        space = _space(request.user, makerspace_id)
        data = WaiverAcceptSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = guest_pass_lifecycle.stamp_waiver(request.user, _own_pass(request.user, space, pass_id),
                                                read_version=data.validated_data.get("version") or None)
        return Response(HolderPassSerializer(row).data, headers={"Cache-Control": PRIVATE_NO_STORE})


# line-web-02-r4 F4: both shapes the route answers, so a client generated from the schema types the default call.
SPONSOR_GUESTS_RESPONSE = PolymorphicProxySerializer(
    component_name="SponsorGuestsResponse", serializers=[SponsorGuestSerializer(many=True), SponsorGuestPageSerializer],
    resource_type_field_name=None, many=False)  # many=False lets spectacular keep the list member


class SponsoredGuestsView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle, SponsorGuestInviteThrottle]
    throttle_scope = "member_card_resolve"  # m17: people lookups share the card-resolve budget

    @extend_schema(tags=[MEMBER_TAG], summary="Guests you brought",
                   description="Name, date, status and whether items are outstanding. Nothing else about "
                               "the guest. A guest is listed once they accept or check in, never before. `guest_name` is the "
                               "display name they chose, or their masked e-mail address when they chose none. With `?page` the standard `{count, next, previous, results}` page "
                               "(24 a page, the `SponsorGuestPage` member of the `oneOf`); without it the newest "
                               "100 as a bare list (the array member), as before. "
                               "Needs membership.guest_passes.",
                   operation_id="api_v1_member_makerspaces_guest_passes_sponsored_list",  # published name (2157)
                   parameters=[_PAGE], responses={200: SPONSOR_GUESTS_RESPONSE, **ERRORS})
    def get(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        rows = guest_pass_issue.sponsor_guests(request.user, space).order_by("-valid_from", "-pk")
        if "page" not in request.query_params:
            return Response(SponsorGuestSerializer(rows[:100], many=True).data)
        paginator = _MemberListPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        return paginator.get_paginated_response(SponsorGuestSerializer(page, many=True).data)

    @extend_schema(tags=[MEMBER_TAG], summary="Bring a guest",
                   description="You must be an active member of the required tenure, checked in on site when "
                               "the space asks for it, eligible to sponsor, and within the guest limits. "
                               "Once sponsor admission passes, guest-side refusals and unknown e-mails "
                               "receive the same 202 response as a successful issue, and every address invited today counts towards the limit until it is taken back. "
                               "At most 10 invitations an hour (429) and 20 a day (400 sponsor_daily_invites).",
                   request=SponsorInputSerializer, responses={202: SponsorResultSerializer, **ERRORS,
                       409: OpenApiResponse(response=AccountFailureSerializer,
                           description="operation_id_reused: the operation ID names different issuing details.")})
    def post(self, request, makerspace_id):
        space = _space(request.user, makerspace_id, write=request)
        data = SponsorInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        guest_pass_sponsoring.invite_guest(request.user, space, data.validated_data["email"],
                                           operation_id=data.validated_data.get("operation_id"))
        return Response({"detail": _GENERIC}, status=status.HTTP_202_ACCEPTED)


class SponsoredInvitesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[MEMBER_TAG], summary="Addresses you invited today",
                   description="Your own typed addresses that still use one of your places today, newest first (at most 20 a "
                               "day). It says nothing about whether an address has an account. A guest who takes part "
                               "moves to the list of guests you brought. Needs membership.guest_passes.",
                   responses={200: SponsorInviteSerializer(many=True), **ERRORS})
    def get(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        rows = open_invites(request.user, space, timezone.now()).order_by("-pk")
        return Response(SponsorInviteSerializer(rows, many=True).data, headers={"Cache-Control": PRIVATE_NO_STORE})


class SponsoredInviteWithdrawView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle, SponsorGuestInviteThrottle]
    throttle_scope = "member_card_resolve"

    @extend_schema(tags=[MEMBER_TAG], summary="Take a guest invitation back",
                   description="By the address you typed today. The answer is the same for every address. The place is free "
                               "at once, and a pass the guest has not used yet ends. A guest who has taken part is in "
                               "the list and is withdrawn there. Shares the 10 an hour with inviting (429). Audited.",
                   request=SponsorWithdrawSerializer, responses={202: SponsorResultSerializer, **ERRORS})
    def post(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        data = SponsorWithdrawSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        guest_pass_sponsoring.withdraw_invite(request.user, space, data.validated_data["email"])
        return Response({"detail": _TAKEN_BACK}, status=status.HTTP_202_ACCEPTED)


class SponsoredGuestRevokeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[MEMBER_TAG], summary="Withdraw a guest's pass",
                   description="Only the sponsor of that pass. Needs membership.guest_passes.",
                   request=RevokeInputSerializer, responses={200: SponsorGuestSerializer, **ERRORS})
    def post(self, request, makerspace_id, pass_id):
        space = _space(request.user, makerspace_id)
        row = get_object_or_404(guest_pass_issue.sponsor_guests(request.user, space), pk=pass_id)
        data = RevokeInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(SponsorGuestSerializer(
            guest_pass_lifecycle.revoke_pass(request.user, row, data.validated_data["reason"])).data)


class MemberDayPassListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[MEMBER_TAG], summary="Day passes you can buy here",
                   responses={200: MemberDayPassSerializer(many=True), **ERRORS})
    def get(self, request, makerspace_id):
        space = _space(request.user, makerspace_id, "day_passes")
        return Response(MemberDayPassSerializer(guest_pass_day.public_products(space), many=True).data)


class DayPassPurchaseView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[MEMBER_TAG], summary="Buy a day pass",
                   description="Issues the pass for today or a later local day. A priced pass records the "
                               "amount owed first; it unlocks once the charge is paid or waived (online when "
                               "online payments are on, otherwise at the desk). Needs membership.day_passes. "
                               "409 operation_id_reused if the day, product, holder or actor changed.",
                   request=PurchaseSerializer, responses={201: PurchaseResultSerializer, **ERRORS,
                       409: OpenApiResponse(response=AccountFailureSerializer,
                           description="operation_id_reused: the operation ID names different issuing details.")})
    def post(self, request, makerspace_id, product_id):
        space = _space(request.user, makerspace_id, "day_passes")
        data = PurchaseSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        product = get_object_or_404(DayPassProduct, pk=product_id, makerspace=space, is_public=True)
        row, payment = guest_pass_day.sell_day_pass(
            request.user, space, request.user, product, day=data.validated_data.get("day"),
            operation_id=data.validated_data.get("operation_id"))
        return Response(PurchaseResultSerializer({
            "pass_id": row.pk, "status": row.status, "payment_id": payment.pk if payment else None,
            "payment_status": payment.status if payment else None,
            "amount": format(payment.amount, f".{minor_unit_exponent(payment.currency)}f") if payment else "0",
            "currency": payment.currency if payment else product.currency}).data, status=status.HTTP_201_CREATED)


class PublicDayPassListView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(tags=[PUBLIC_TAG], summary="Day passes on sale at a space",
                   description="Name and price only. 404 when guest passes or day passes are off.",
                   responses={200: PublicDayPassSerializer(many=True),
                              404: OpenApiResponse(description="Unknown space, or the feature is off.")})
    def get(self, request, makerspace_slug):
        space = get_object_or_404(servable_queryset(), slug=makerspace_slug)
        require_membership_feature(space, "guest_passes")
        require_membership_feature(space, "day_passes")
        return Response(PublicDayPassSerializer(guest_pass_day.public_products(space), many=True).data)

