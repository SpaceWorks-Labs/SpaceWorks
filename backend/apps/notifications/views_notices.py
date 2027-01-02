"""Space notice board routes (decision 980): staff post and history, member reading and dismissing, public read.

* Staff (`manage_members`): `GET/POST admin/makerspaces/<id>/space-notices`, `PATCH/DELETE .../<pk>`
  (DELETE removes: the row stays in the history list). 403 without the action, 404 outside the space or while
  the board is off.
* Member: `GET member/makerspaces/<id>/space-notices`, `POST .../<pk>/dismiss` (404 for a non-member).
* Public: `GET public/<slug>/notices/` -- live notices whose audience is everyone, nothing else.
"""
from django.http import Http404
from django.utils import timezone
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, gate_local_action
from apps.makerspaces.lookup import get_public_makerspace
from apps.makerspaces.member_activity_service import active_membership
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import servable_queryset
from apps.makerspaces.paged_lists import paged_response
from apps.notifications import notice_units, notices
from apps.notifications.serializers_notices import (
    SpaceNoticePatchSerializer, SpaceNoticeWriteSerializer, SpaceNoticeReaderSerializer, SpaceNoticeStaffListSerializer,
    SpaceNoticeImageInputSerializer, SpaceNoticeStaffSerializer,
)
from apps.openapi_errors import errors
from apps.apiclients.throttling import ClientTierRateThrottle
from apps.constants import PRIVATE_NO_STORE_HEADERS

TAG = "Member communication"
MANAGE = rbac.Action.MANAGE_MEMBERS


def _staff_space(request, makerspace_id):
    return gate_local_action(request.user, MANAGE, servable_queryset(Makerspace.objects.all()), field="pk",
                             before=lambda sid: notices.require_board(Makerspace.objects.get(pk=sid)),
                             pk=makerspace_id)


def _staff_payload(rows, space, request):
    return SpaceNoticeStaffSerializer(rows, many=True, context={
        "request": request, "now": timezone.now(), "space": space}).data


def _one(request, notice, space):
    """One notice as this staff member may see it (`notice_units.staff_rows`)."""
    return _staff_payload(notice_units.staff_rows(request.user, space).filter(pk=notice.pk), space, request)[0]


def _resolved(space, validated):
    """Turn the space-wall-clock fields into instants in the SPACE's zone (decision 627), not the browser's."""
    from apps.makerspaces.local_time import local_wall_to_utc
    values = dict(validated)
    for local, field in (("starts_local", "starts_at"), ("ends_local", "ends_at")):
        if local in values:
            wall = values.pop(local)
            values[field] = None if wall is None else local_wall_to_utc(space, wall)
    return values


class StaffNoticeListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Notice history for staff",
                   description="Every notice ever posted here, newest first, with its status (live, scheduled, "
                               "ended, removed). Requires manage_members and `notifications.notice_board`. Staff limited "
                               "to one unit see whole-space notices (read only) and their unit's.",
                   parameters=[OpenApiParameter("status", str, required=False),
                               OpenApiParameter("page", int, required=False),
                               OpenApiParameter("page_size", int, required=False)],
                   responses={200: SpaceNoticeStaffListSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id):
        space = notices.require_board(_staff_space(request, makerspace_id))
        now = timezone.now()
        rows = notice_units.staff_rows(request.user, space).order_by("-created_at", "-pk")
        wanted = request.query_params.get("status")
        if wanted == "removed":
            rows = rows.filter(removed_at__isnull=False)
        elif wanted == "scheduled":
            rows = rows.filter(removed_at__isnull=True, starts_at__gt=now)
        elif wanted == "ended":
            rows = rows.filter(removed_at__isnull=True, starts_at__lte=now, ends_at__lte=now)
        elif wanted == "live":
            rows = rows.filter(notices.live_q(now))
        return paged_response(self, request, rows, SpaceNoticeStaffSerializer, request=request, now=now, space=space)

    @extend_schema(tags=[TAG], summary="Post a notice",
                   description="Staff limited to one unit post to that unit's members only: `audience: public` "
                               "answers 403 `unit_scope_forbids`.", request=SpaceNoticeWriteSerializer,
                   responses={201: SpaceNoticeStaffSerializer, **errors(400, 401, 403, 404, 423)})
    def post(self, request, makerspace_id):
        space = notices.require_board(_staff_space(request, makerspace_id))
        data = SpaceNoticeWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        notice = notices.post(request.user, space.pk, _resolved(space, data.validated_data))
        return Response(_one(request, notice, space), status=201)


class StaffNoticeDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Edit a notice", request=SpaceNoticePatchSerializer,
                   responses={200: SpaceNoticeStaffSerializer, **errors(400, 401, 403, 404, 423)})
    def patch(self, request, makerspace_id, pk):
        space = notices.require_board(_staff_space(request, makerspace_id))
        data = SpaceNoticePatchSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        notice = notices.update(request.user, space.pk, pk, _resolved(space, data.validated_data))
        return Response(_one(request, notice, space))

    @extend_schema(tags=[TAG], summary="Remove a notice", request=None,
                   description="The notice stops showing at once; its row stays in the history list.",
                   responses={200: SpaceNoticeStaffSerializer, **errors(401, 403, 404, 423)})
    def delete(self, request, makerspace_id, pk):
        space = notices.require_board(_staff_space(request, makerspace_id))
        notice = notices.remove(request.user, space.pk, pk)
        return Response(_one(request, notice, space))


def _member_space(request, makerspace_id):
    membership = active_membership(request.user, makerspace_id)
    if membership is None:
        raise Http404
    return notices.require_board(membership.makerspace)


class MemberNoticeListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[TAG], summary="My space notices", request=None,
                   description="Live notices for members and everyone that this member has not dismissed, pinned "
                               "first. Each is labelled `space_notice`: these are the space speaking, never "
                               "facts derived from the member's own records.",
                   responses={200: SpaceNoticeReaderSerializer(many=True), **errors(401, 404)})
    def get(self, request, makerspace_id):
        space = _member_space(request, makerspace_id)
        rows = notices.member_notices(space, request.user)
        return Response(SpaceNoticeReaderSerializer(rows, many=True).data, headers=PRIVATE_NO_STORE_HEADERS)


class MemberNoticeDismissView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[TAG], summary="Dismiss a notice for myself", request=None,
                   responses={204: None, **errors(401, 404, 423)})
    def post(self, request, makerspace_id, pk):
        space = _member_space(request, makerspace_id)
        notices.dismiss(request.user, space, pk)
        return Response(status=204)


class PublicNoticeListView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = "public_read"

    @extend_schema(tags=[TAG], auth=[], summary="Public space notices", request=None,
                   description="Live notices posted for everyone. Members-only notices are never listed.",
                   responses={200: SpaceNoticeReaderSerializer(many=True), **errors(404, 429)})
    def get(self, request, makerspace_slug):
        space = get_public_makerspace(makerspace_slug)
        rows = notices.public_notices(space)
        return Response(SpaceNoticeReaderSerializer(rows, many=True).data, headers={"Cache-Control": "no-store"})


class StaffNoticeImageView(APIView):
    """`POST` (multipart `file`, `alt_text`) attaches the picture, `DELETE` detaches it, `GET` previews it."""

    permission_classes = [IsActiveStaff]
    parser_classes = [MultiPartParser]

    @extend_schema(tags=[TAG], summary="Attach a picture to a notice", request=SpaceNoticeImageInputSerializer,
                   description="Goes through the page builder's private image pipeline (5 MB, converted to WebP, "
                               "metadata stripped, counted in the space's storage). Needs manage_members and "
                               "page-editing authority.",
                   responses={201: SpaceNoticeStaffSerializer, **errors(400, 401, 403, 404, 409, 413, 423, 503)})
    def post(self, request, makerspace_id, pk):
        space = notices.require_board(_staff_space(request, makerspace_id))
        data = SpaceNoticeImageInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        notice = notices.set_image(request.user, space.pk, pk, data.validated_data["file"],
                                   data.validated_data["alt_text"])
        return Response(_one(request, notice, space), status=201)

    @extend_schema(tags=[TAG], summary="Detach a notice's picture", request=None,
                   responses={200: SpaceNoticeStaffSerializer, **errors(401, 403, 404, 423)})
    def delete(self, request, makerspace_id, pk):
        space = notices.require_board(_staff_space(request, makerspace_id))
        return Response(_one(request, notices.clear_image(request.user, space.pk, pk), space))

    @extend_schema(tags=[TAG], summary="Preview a notice's picture", request=None,
                   responses={200: OpenApiResponse(bytes, description="Private WebP image; no-store."),
                              **errors(401, 403, 404)})
    def get(self, request, makerspace_id, pk):
        space = notices.require_board(_staff_space(request, makerspace_id))
        notice = get_object_or_404(notice_units.staff_rows(request.user, space).select_related("image_asset"), pk=pk)
        return notices.image_response(space, notice)


class MemberNoticeImageView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[TAG], summary="A space notice's picture", request=None,
                   description="Only for a notice this member may read now (members and everyone, live).",
                   responses={200: OpenApiResponse(bytes, description="Private WebP image; no-store."),
                              **errors(401, 404)})
    def get(self, request, makerspace_id, pk):
        space = _member_space(request, makerspace_id)
        notice = get_object_or_404(notice_units.for_reader(
            notices.readable_live(space), request.user, space).select_related("image_asset"), pk=pk)
        return notices.image_response(space, notice)


class PublicNoticeImageView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = "public_read"

    @extend_schema(tags=[TAG], auth=[], summary="A public space notice's picture", request=None,
                   description="Only for a live notice posted for everyone; a members-only notice's picture is a 404.",
                   responses={200: OpenApiResponse(bytes, description="Private WebP image; no-store."),
                              **errors(404, 429)})
    def get(self, request, makerspace_slug, pk):
        space = get_public_makerspace(makerspace_slug)
        notice = get_object_or_404(notices.public_notices(space).select_related("image_asset"), pk=pk)
        return notices.image_response(space, notice)
