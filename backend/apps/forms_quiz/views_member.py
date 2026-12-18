"""Member routes for tests (JOIN-B2): list, read without the answer key, submit, own attempts.

`/api/v1/member/makerspaces/<id>/quizzes...`. Only an active member of the space, with `membership.quizzes` on, may
see anything (404 otherwise, never a hint that the test exists). Reads strip the answer key and feedback; results
obey the test's `show_results` setting. A member only ever reads their own attempts.
"""
from uuid import UUID

from django.db.models import Count, Exists, OuterRef, Q
from django.http import Http404
from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema, OpenApiParameter
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.account_kind_guards import require_member_account
from apps.makerspaces.member_activity_service import active_membership
from apps.makerspaces.membership_features import require_membership_feature
from apps.openapi_errors import errors
from . import services_attempts as attempts
from .models import Quiz, QuizAttempt
from .serializers import (MemberQuizAttemptListSerializer, MemberQuizListSerializer, QuizAttemptMemberSerializer,
                          QuizAttemptSubmitSerializer, QuizMemberListItemSerializer, QuizMemberSerializer)
from .views_staff import LIST_CAP, TAG
from apps.constants import PRIVATE_NO_STORE_HEADERS


def _membership(request, makerspace_id):
    membership = active_membership(request.user, makerspace_id)
    if membership is None or request.user.access_status != "active":
        raise Http404
    require_membership_feature(membership.makerspace, "quizzes")
    return membership


def _accessible_quizzes(membership, *, history=False):
    rows = Quiz.objects.filter(makerspace_id=membership.makerspace_id)
    if not history:
        return rows.filter(archived_at__isnull=True)
    attempts = QuizAttempt.objects.filter(quiz_id=OuterRef("pk"), membership=membership)
    return rows.filter(Q(archived_at__isnull=True) | Exists(attempts))


def _quiz(membership, pk, *, history=False):
    quiz = _accessible_quizzes(membership, history=history).filter(pk=pk).first()
    if quiz is None:
        raise Http404
    return quiz


class MemberQuizListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[TAG], summary="Available tests and archived tests I attempted", responses={
        200: MemberQuizListSerializer, **errors(400, 401, 404)},
        parameters=[OpenApiParameter("search", str, description="Filter by test title.")])
    def get(self, request, makerspace_id):
        membership = _membership(request, makerspace_id)
        rows = _accessible_quizzes(membership, history=True)
        search = (request.query_params.get("search") or "").strip()
        if len(search) > 200:
            raise ValidationError({"search": gettext("Enter at most 200 characters.")})
        if search:
            rows = rows.filter(title__icontains=search)
        count = rows.count()
        rows = rows.annotate(member_attempt_count=Count("attempts", filter=Q(attempts__membership=membership,
            attempts__makerspace_id=membership.makerspace_id)))
        data = QuizMemberListItemSerializer(rows[:LIST_CAP], many=True, context={"membership": membership}).data
        return Response({"count": count, "truncated": count > len(data), "results": data}, headers=PRIVATE_NO_STORE_HEADERS)


class MemberQuizView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[TAG], summary="Read a test (no answer key)", responses={
        200: QuizMemberSerializer, **errors(401, 404)})
    def get(self, request, makerspace_id, pk):
        membership = _membership(request, makerspace_id)
        return Response(QuizMemberSerializer(_quiz(membership, pk), context={"membership": membership}).data,
                        headers=PRIVATE_NO_STORE_HEADERS)


class MemberAttemptsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[TAG], summary="My attempts at a test", responses={
        200: MemberQuizAttemptListSerializer, **errors(401, 404)})
    def get(self, request, makerspace_id, pk):
        membership = _membership(request, makerspace_id)
        quiz = _quiz(membership, pk, history=True)
        rows = QuizAttempt.objects.filter(quiz=quiz, membership=membership).select_related("quiz", "makerspace")
        archived = quiz.archived_at is not None
        return Response({"archived": archived, "attempts_left": 0 if archived else attempts.attempts_left(quiz, membership),
                         "results": QuizAttemptMemberSerializer(rows.order_by("-number"), many=True).data},
                        headers=PRIVATE_NO_STORE_HEADERS)

    @extend_schema(tags=[TAG], summary="Submit an attempt", request=QuizAttemptSubmitSerializer,
                   parameters=[OpenApiParameter("Idempotency-Key", UUID, OpenApiParameter.HEADER,
                                                description="Optional UUID. A matching retry returns the same attempt.")],
                   description="Graded at once against the revision read; open answers wait for staff. Refused with "
                               "`attempts_exhausted` or `already_passed`. Evidence of the attempt is audited.",
                   responses={201: QuizAttemptMemberSerializer, **errors(
                       400, 401, 403, 404, 409,
                       e400="Validation failed, the member has no attempts left, or the member already passed.",
                       e403="This operation requires a personal account (`member_account_required`).",
                       e409="The member has an attempt waiting for grading (`awaiting_review`), or the test changed "
                            "since the member read it (`quiz_changed`), or the key was reused for another "
                            "submission (`idempotency_conflict`).")})
    def post(self, request, makerspace_id, pk):
        require_member_account(request.user)
        membership = _membership(request, makerspace_id)
        quiz = _quiz(membership, pk)
        data = QuizAttemptSubmitSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        key = request.headers.get("Idempotency-Key")
        try:
            operation_id = UUID(key) if key is not None else None
        except ValueError:
            raise ValidationError({"detail": gettext("Enter a valid UUID.")}, code="invalid_idempotency_key") from None
        attempt = attempts.submit_attempt(request.user, quiz, data.validated_data["answers"],
                                        data.validated_data.get("revision"), operation_id=operation_id)
        return Response(QuizAttemptMemberSerializer(attempt).data, status=201, headers=PRIVATE_NO_STORE_HEADERS)
