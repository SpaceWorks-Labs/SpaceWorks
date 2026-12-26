"""Staff results, attempts list and manual grading (JOIN-B2). People are in scope here, so every query is narrowed by
the actor's member-unit scope (`allowed_member_ids`): a unit-scoped actor never sees an out-of-scope member's attempt.
"""
from collections import Counter
import csv
from io import TextIOWrapper
from tempfile import SpooledTemporaryFile

from django.db.models import Q
from django.http import FileResponse, Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.pii_presentation import require_pii_access
from apps.admin_api.permissions import IsActiveStaff
from apps.audit.services import record
from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.member_unit_scope import allowed_member_ids
from apps.openapi_errors import errors
from apps.operations.report_exports import _export_cell
from apps.tenant_migration.gate_runtime import tenant_write
from . import services_attempts as attempts
from .models import QuizAttempt
from .serializers import (QuizAttemptDetailSerializer, QuizAttemptFilterSerializer, QuizAttemptListSerializer,
                          QuizAttemptStaffSerializer, QuizGradeInputSerializer, QuizResultsSerializer, person)
from .views_staff import TAG, quiz_row, quiz_space
from apps.constants import PRIVATE_NO_STORE_HEADERS

LIST_CAP = 24
RESULT_CAP = 2000
CHOICE_KINDS = {"single_choice", "dropdown", "multi_choice", "yes_no"}


def scoped_attempts(request, space, quiz=None):
    rows = QuizAttempt.objects.filter(makerspace=space, membership__makerspace=space, quiz__makerspace=space)
    rows = rows.select_related("membership__user", "quiz")
    if quiz is not None:
        rows = rows.filter(quiz=quiz)
    allowed = allowed_member_ids(request.user, space.pk, rbac.Action.MANAGE_MEMBERS)
    return rows if allowed is None else rows.filter(membership_id__in=allowed)


def _chosen(question, value):
    if question["type"] == "yes_no":
        return ["yes" if value else "no"]
    if question["type"] == "multi_choice":
        return list(value.get("option_ids", []))
    return [value.get("option_id")]


def summarise(schema, rows):
    """Per-question counts from the stored verdicts, plus an option histogram for choice questions."""
    stats = {q["id"]: {"id": q["id"], "label": q["label"], "type": q["type"], "answered": 0, "correct": 0,
                       "incorrect": 0, "pending": 0, "points": 0, "max_points": 0, "choices": Counter(),
                       "option_labels": {option["id"]: option["label"] for option in q.get("options", [])}}
             for q in schema["questions"]}
    types = {q["id"]: q for q in schema["questions"]}
    for attempt in rows:
        given = {a["id"]: a["value"] for a in attempts.readable_answers(attempt) if "value" in a}
        for verdict in attempt.result.get("questions", []):
            stat = stats.get(verdict["id"])
            if stat is None:
                continue
            stat["max_points"] += verdict["max_points"]
            stat["points"] += verdict["points"]
            stat[verdict["status"]] += 1
        for qid, value in given.items():
            stat = stats.get(qid)
            if stat is None:
                continue
            stat["answered"] += 1
            if types[qid]["type"] in CHOICE_KINDS and isinstance(value, (dict, bool)):
                stat["choices"].update(_chosen(types[qid], value))
    return [{**s, "choices": dict(s["choices"])} for s in stats.values()]


class QuizResultsView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Results with per-question summaries", responses={
        200: QuizResultsSerializer, **errors(401, 403, 404)},
        description="Summarises up to 2000 attempts of the current revision. Older revisions are listed in attempts.")
    def get(self, request, makerspace_id, pk):
        space = quiz_space(request, makerspace_id)
        quiz = quiz_row(space, pk)
        rows = list(scoped_attempts(request, space, quiz).filter(quiz_revision=quiz.revision)[:RESULT_CAP])
        by_status = Counter(r.status for r in rows)
        scored = [r.result["percent"] for r in rows if r.result.get("percent") is not None]
        return Response({
            "quiz_id": quiz.pk, "revision": quiz.revision, "attempts": len(rows),
            "passed": by_status["passed"], "failed": by_status["failed"], "pending_review": by_status["pending_review"],
            "average_percent": round(sum(scored) / len(scored), 2) if scored else None,
            "questions": summarise(quiz.schema, rows)}, headers=PRIVATE_NO_STORE_HEADERS)


class QuizAttemptsView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Attempts of a test",
                   parameters=[QuizAttemptFilterSerializer, OpenApiParameter("page", int)],
                   responses={200: QuizAttemptListSerializer, **errors(400, 401, 403, 404)})
    def get(self, request, makerspace_id, pk):
        space = quiz_space(request, makerspace_id)
        rows = _filtered_attempts(request, space, quiz_row(space, pk))
        paginator = PageNumberPagination()
        paginator.page_size = LIST_CAP
        page = paginator.paginate_queryset(rows, request, view=self)
        # Decision 2094: the standard envelope only; `next` says whether more follow.
        response = paginator.get_paginated_response(QuizAttemptStaffSerializer(page, many=True).data)
        for name, value in PRIVATE_NO_STORE_HEADERS.items():
            response[name] = value
        return response


def _filtered_attempts(request, space, quiz):
    filters = QuizAttemptFilterSerializer(data=request.query_params)
    filters.is_valid(raise_exception=True)
    rows = scoped_attempts(request, space, quiz).order_by("-submitted_at", "-pk")
    if status := filters.validated_data.get("status"):
        rows = rows.filter(status=status)
    terms = filters.validated_data.get("search", "").split()
    if terms:
        require_pii_access(request.user, space.pk)
    for term in terms:
        rows = rows.filter(Q(membership__user__first_name__icontains=term)
                           | Q(membership__user__last_name__icontains=term)
                           | Q(membership__user__email__icontains=term))
    return rows


class QuizAttemptExportView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Download matching test attempts as CSV",
                   description="Exports attempt outcomes and scores without answers or the answer key.",
                   parameters=[QuizAttemptFilterSerializer],
                   responses={(200, "text/csv"): OpenApiTypes.BINARY, **errors(400, 401, 403, 404, 423)})
    def get(self, request, makerspace_id, pk):
        space = quiz_space(request, makerspace_id)
        quiz = quiz_row(space, pk)
        require_pii_access(request.user, space.pk)
        rows = _filtered_attempts(request, space, quiz)
        # Materialize under request scoping. The response iterator only reads the spool.
        spool = SpooledTemporaryFile(max_size=1024 * 1024)
        try:
            with tenant_write(space.pk):
                count = _write_csv(spool, rows)
                lock_makerspaces((space.pk,), role="write", no_key=True)  # the audit row is a space write
                record(request.user, "quiz.attempts_exported", makerspace=space, target=quiz,
                       meta={"row_count": count, "status": request.query_params.get("status", "")})
            spool.seek(0)
            return FileResponse(spool, as_attachment=True, filename=f"quiz-{pk}-attempts.csv",
                                content_type="text/csv; charset=utf-8", headers=PRIVATE_NO_STORE_HEADERS)
        except BaseException:
            spool.close()
            raise


def _write_csv(spool, rows):
    stream = TextIOWrapper(spool, encoding="utf-8", newline="")
    writer = csv.writer(stream)
    count = 0
    try:
        writer.writerow(["attempt_id", "membership_id", "member_name", "attempt_number", "quiz_revision",
                         "status", "points", "max_points", "percent", "submitted_at", "graded_at"])
        for count, row in enumerate(rows.defer("answers").iterator(chunk_size=1000), 1):
            writer.writerow([row.pk, row.membership_id, _export_cell(person(row.membership.user)), row.number,
                             row.quiz_revision, row.status, row.result.get("points"), row.result.get("max_points"),
                             row.result.get("percent"), row.submitted_at.isoformat(),
                             row.graded_at.isoformat() if row.graded_at else ""])
    finally:
        stream.detach()
    return count


class AttemptDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="One attempt with the member's answers and the schema it was graded on",
                   responses={200: QuizAttemptDetailSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id, pk):
        attempt = _attempt(request, makerspace_id, pk)
        return Response({**QuizAttemptStaffSerializer(attempt).data, "answers": attempts.readable_answers(attempt),
                         "schema": attempts.attempt_schema(attempt)}, headers=PRIVATE_NO_STORE_HEADERS)


class AttemptGradeView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Grade open answers", request=QuizGradeInputSerializer,
                   description="Awards points to open questions awaiting review. Once none are left the attempt "
                               "becomes passed or failed against the pass mark.",
                   responses={200: QuizAttemptStaffSerializer, **errors(400, 401, 403, 404)})
    def post(self, request, makerspace_id, pk):
        attempt = _attempt(request, makerspace_id, pk)
        data = QuizGradeInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        graded = attempts.grade_attempt(request.user, attempt, data.validated_data["scores"])
        return Response(QuizAttemptStaffSerializer(graded).data, headers=PRIVATE_NO_STORE_HEADERS)


def _attempt(request, makerspace_id, pk):
    space = quiz_space(request, makerspace_id)
    attempt = scoped_attempts(request, space).filter(pk=pk).first()
    if attempt is None:
        raise Http404
    return attempt
