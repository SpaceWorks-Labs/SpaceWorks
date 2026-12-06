"""Staff results, attempts list and manual grading (JOIN-B2). People are in scope here, so every query is narrowed by
the actor's member-unit scope (`allowed_member_ids`): a unit-scoped actor never sees an out-of-scope member's attempt.
"""
from collections import Counter

from django.http import Http404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.makerspaces.member_unit_scope import allowed_member_ids
from apps.openapi_errors import errors
from . import services_attempts as attempts
from .models import QuizAttempt
from .serializers import (QuizAttemptDetailSerializer, QuizAttemptListSerializer, QuizAttemptStaffSerializer,
                          QuizGradeInputSerializer, QuizResultsSerializer)
from .views_staff import LIST_CAP, NO_STORE, TAG, quiz_row, quiz_space

RESULT_CAP = 2000
CHOICE_KINDS = {"single_choice", "dropdown", "multi_choice", "yes_no"}


def scoped_attempts(request, space, quiz=None):
    rows = QuizAttempt.objects.filter(makerspace=space).select_related("membership__user", "quiz")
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
            "questions": summarise(quiz.schema, rows)}, headers=NO_STORE)


class QuizAttemptsView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Attempts of a test",
                   parameters=[OpenApiParameter("status", str, required=False)],
                   responses={200: QuizAttemptListSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id, pk):
        space = quiz_space(request, makerspace_id)
        rows = scoped_attempts(request, space, quiz_row(space, pk)).order_by("-submitted_at", "-pk")
        if request.query_params.get("status") in {s.value for s in QuizAttempt.Status}:
            rows = rows.filter(status=request.query_params["status"])
        count = rows.count()
        data = QuizAttemptStaffSerializer(rows[:LIST_CAP], many=True).data
        return Response({"count": count, "truncated": count > len(data), "results": data}, headers=NO_STORE)


class AttemptDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="One attempt with the member's answers and the schema it was graded on",
                   responses={200: QuizAttemptDetailSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id, pk):
        attempt = _attempt(request, makerspace_id, pk)
        return Response({**QuizAttemptStaffSerializer(attempt).data, "answers": attempts.readable_answers(attempt),
                         "schema": attempts.attempt_schema(attempt)}, headers=NO_STORE)


class AttemptGradeView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Grade open answers", request=QuizGradeInputSerializer,
                   description="Awards points to open questions awaiting review. Once none are left the attempt "
                               "becomes passed or failed against the pass mark. A pass grants nothing else.",
                   responses={200: QuizAttemptStaffSerializer, **errors(400, 401, 403, 404)})
    def post(self, request, makerspace_id, pk):
        attempt = _attempt(request, makerspace_id, pk)
        data = QuizGradeInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        graded = attempts.grade_attempt(request.user, attempt, data.validated_data["scores"])
        return Response(QuizAttemptStaffSerializer(graded).data)


def _attempt(request, makerspace_id, pk):
    space = quiz_space(request, makerspace_id)
    attempt = scoped_attempts(request, space).filter(pk=pk).first()
    if attempt is None:
        raise Http404
    return attempt
