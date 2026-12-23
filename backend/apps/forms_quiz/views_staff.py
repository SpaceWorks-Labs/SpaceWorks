"""Staff routes for tests (JOIN-B2): build, edit, archive, version history + diff, preview.

All under `/api/v1/admin/makerspaces/<id>/quizzes...`. Gate: `manage_members` + the `membership.quizzes` switch;
404 when the switch is off or the row belongs to another space, 403 when visible without the action.
Every write goes through `services_quiz` (audited, one immutable `FormVersion` per schema change).
"""
from django.core.exceptions import ValidationError as SchemaError
from django.db.models import Count, Q
from django.http import Http404
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.views_membership_l4_common import staff_space
from apps.forms_schema import validate_form_schema
from apps.forms_schema.quiz import strip_for_member
from apps.makerspaces.member_unit_scope import allowed_member_ids
from apps.openapi_errors import errors
from . import services_quiz as services
from .models import FormVersion, Quiz
from .serializers import (QuizInputSerializer, QuizListItemSerializer, QuizListSerializer, QuizPatchSerializer,
                          QuizPreviewInputSerializer, QuizPreviewOutputSerializer, QuizStaffSerializer,
                          QuizVersionDiffSerializer, QuizVersionListSerializer)
from apps.constants import PRIVATE_NO_STORE_HEADERS

TAG = "Membership tests"
#: Page size of the quiz lists: the standing `{count, next, previous, results}` envelope (decision 2094).
LIST_CAP = 24
PAGE = OpenApiParameter("page", int, required=False)


def paged(request, view, rows, page_size, serialize):
    """One DRF page of `rows`; `serialize(page)` renders it. Private: every quiz list is per-actor."""
    pager = PageNumberPagination()
    pager.page_size = page_size
    page = pager.paginate_queryset(rows, request, view=view)
    response = pager.get_paginated_response(serialize(page))
    for name, value in PRIVATE_NO_STORE_HEADERS.items():
        response[name] = value
    return response


def quiz_space(request, makerspace_id):
    return staff_space(request.user, makerspace_id, services.FEATURE)


def quiz_row(space, pk):
    row = Quiz.objects.filter(makerspace=space, pk=pk).first()
    if row is None:
        raise Http404
    return row


class QuizListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Tests of the space",
                   description="Attempt totals include only members the staff actor may manage.",
                   parameters=[OpenApiParameter("archived", bool, required=False), PAGE],
                   responses={200: QuizListSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id):
        space = quiz_space(request, makerspace_id)
        rows = Quiz.objects.filter(makerspace=space, archived_at__isnull=request.query_params.get("archived") != "1")
        allowed = allowed_member_ids(request.user, space.pk, services.MANAGE)
        attempt_scope = Q(attempts__makerspace=space)
        if allowed is not None:
            attempt_scope &= Q(attempts__membership_id__in=allowed)
        rows = rows.annotate(attempt_count=Count("attempts", filter=attempt_scope)).order_by("title", "pk")
        return paged(request, self, rows, LIST_CAP, lambda page: QuizListItemSerializer(
            page, many=True, context={"attempt_counts": {row.pk: row.attempt_count for row in page}}).data)

    @extend_schema(tags=[TAG], summary="Create a test", request=QuizInputSerializer,
                   description="Validates the schema with the test rules (answer key, points, pass mark). "
                               "Writes revision 1 and its version snapshot.",
                   responses={201: QuizStaffSerializer, **errors(400, 401, 403, 404)})
    def post(self, request, makerspace_id):
        space = quiz_space(request, makerspace_id)
        data = QuizInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        quiz = services.create_quiz(request.user, space, **data.validated_data)
        return Response(QuizStaffSerializer(quiz).data, status=201, headers=PRIVATE_NO_STORE_HEADERS)


class QuizDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="One test with its answer key", responses={
        200: QuizStaffSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id, pk):
        quiz = quiz_row(quiz_space(request, makerspace_id), pk)
        return Response(QuizStaffSerializer(quiz).data, headers=PRIVATE_NO_STORE_HEADERS)

    @extend_schema(tags=[TAG], summary="Edit a test", request=QuizPatchSerializer,
                   description="A schema change that differs from the current one bumps the revision and stores a "
                               "new version; members mid-attempt are graded against the revision they received.",
                   responses={200: QuizStaffSerializer, **errors(400, 401, 403, 404)})
    def patch(self, request, makerspace_id, pk):
        quiz = quiz_row(quiz_space(request, makerspace_id), pk)
        data = QuizPatchSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        updated = services.update_quiz(request.user, quiz, **data.validated_data)
        return Response(QuizStaffSerializer(updated).data, headers=PRIVATE_NO_STORE_HEADERS)


class QuizArchiveView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Archive a test", request=None,
                   description="Members can no longer take it; attempts and results are kept.",
                   responses={200: QuizStaffSerializer, **errors(401, 403, 404, 409,
                              e409="quiz_required_by_machine: detach the test before archiving.")})
    def post(self, request, makerspace_id, pk):
        quiz = quiz_row(quiz_space(request, makerspace_id), pk)
        return Response(QuizStaffSerializer(services.set_archived(request.user, quiz, True)).data,
                        headers=PRIVATE_NO_STORE_HEADERS)

    @extend_schema(tags=[TAG], summary="Restore an archived test", request=None,
                   responses={200: QuizStaffSerializer, **errors(401, 403, 404)})
    def delete(self, request, makerspace_id, pk):
        quiz = quiz_row(quiz_space(request, makerspace_id), pk)
        return Response(QuizStaffSerializer(services.set_archived(request.user, quiz, False)).data,
                        headers=PRIVATE_NO_STORE_HEADERS)


class QuizVersionsView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Version history", responses={
        200: QuizVersionListSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id, pk):
        quiz = quiz_row(quiz_space(request, makerspace_id), pk)
        rows = FormVersion.objects.filter(makerspace=quiz.makerspace, form_key=quiz.form_key).order_by("-revision")
        return Response({"current": quiz.revision, "results": list(rows.values("revision", "created_at", "created_by"))},
                        headers=PRIVATE_NO_STORE_HEADERS)


class QuizVersionDiffView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Difference between two versions",
                   parameters=[OpenApiParameter("from", int, required=True), OpenApiParameter("to", int, required=True)],
                   responses={200: QuizVersionDiffSerializer, **errors(400, 401, 403, 404)})
    def get(self, request, makerspace_id, pk):
        quiz = quiz_row(quiz_space(request, makerspace_id), pk)
        try:
            old, new = int(request.query_params["from"]), int(request.query_params["to"])
        except (KeyError, ValueError):
            raise ValidationError({"detail": gettext("Send from and to as revision numbers.")}) from None
        diff = services.version_diff(quiz, old, new)
        if diff is None:
            raise Http404
        return Response({"from_revision": old, "to_revision": new, **diff}, headers=PRIVATE_NO_STORE_HEADERS)


class QuizPreviewView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Preview a draft test", request=QuizPreviewInputSerializer,
                   description="Validates the draft exactly as saving would, without writing anything, and returns "
                               "the normalised schema plus the answer-key-free view a member would receive.",
                   responses={200: QuizPreviewOutputSerializer, **errors(400, 401, 403, 404)})
    def post(self, request, makerspace_id):
        quiz_space(request, makerspace_id)
        data = QuizPreviewInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        raw = data.validated_data["schema"]
        if not isinstance(raw, dict):
            raise ValidationError({"schema": gettext("Send the test as a form schema.")})
        try:
            schema = validate_form_schema({**raw, "schema_version": 2, "revision": 1, "form_id": raw.get("form_id", "quiz")},
                                          context="quiz")
        except SchemaError as exc:
            raise ValidationError({"schema": " ".join(exc.messages), "code": exc.code or "invalid_form_schema"}) from exc
        return Response({"schema": schema, "member_schema": strip_for_member(schema)}, headers=PRIVATE_NO_STORE_HEADERS)
