"""Member routes for tests (JOIN-B2): list, read without the answer key, submit, own attempts.

`/api/v1/member/makerspaces/<id>/quizzes...`. Only an active member of the space, with `membership.quizzes` on, may
see anything (404 otherwise, never a hint that the test exists). Reads strip the answer key and feedback; results
obey the test's `show_results` setting. A member only ever reads their own attempts.
"""
from django.http import Http404
from drf_spectacular.utils import extend_schema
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
from .views_staff import LIST_CAP, NO_STORE, TAG


def _membership(request, makerspace_id):
    membership = active_membership(request.user, makerspace_id)
    if membership is None or request.user.access_status != "active":
        raise Http404
    require_membership_feature(membership.makerspace, "quizzes")
    return membership


def _quiz(membership, pk):
    quiz = Quiz.objects.filter(makerspace_id=membership.makerspace_id, pk=pk, archived_at__isnull=True).first()
    if quiz is None:
        raise Http404
    return quiz


class MemberQuizListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[TAG], summary="Tests I can take", responses={
        200: MemberQuizListSerializer, **errors(401, 404)})
    def get(self, request, makerspace_id):
        membership = _membership(request, makerspace_id)
        rows = Quiz.objects.filter(makerspace_id=membership.makerspace_id, archived_at__isnull=True)
        count = rows.count()
        data = QuizMemberListItemSerializer(rows[:LIST_CAP], many=True, context={"membership": membership}).data
        return Response({"count": count, "truncated": count > len(data), "results": data}, headers=NO_STORE)


class MemberQuizView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[TAG], summary="Read a test (no answer key)", responses={
        200: QuizMemberSerializer, **errors(401, 404)})
    def get(self, request, makerspace_id, pk):
        membership = _membership(request, makerspace_id)
        return Response(QuizMemberSerializer(_quiz(membership, pk), context={"membership": membership}).data,
                        headers=NO_STORE)


class MemberAttemptsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[TAG], summary="My attempts at a test", responses={
        200: MemberQuizAttemptListSerializer, **errors(401, 404)})
    def get(self, request, makerspace_id, pk):
        membership = _membership(request, makerspace_id)
        quiz = _quiz(membership, pk)
        rows = QuizAttempt.objects.filter(quiz=quiz, membership=membership).select_related("quiz", "makerspace")
        return Response({"attempts_left": attempts.attempts_left(quiz, membership),
                         "results": QuizAttemptMemberSerializer(rows.order_by("-number"), many=True).data},
                        headers=NO_STORE)

    @extend_schema(tags=[TAG], summary="Submit an attempt", request=QuizAttemptSubmitSerializer,
                   description="Graded at once against the revision read; open answers wait for staff. Refused with "
                               "`attempts_exhausted` or `already_passed`. Evidence of the attempt is audited.",
                   responses={201: QuizAttemptMemberSerializer, **errors(
                       400, 401, 403, 404, 409,
                       e400="Validation failed, the member has no attempts left, or the member already passed.",
                       e403="This operation requires a personal account (`member_account_required`).",
                       e409="The member has an attempt waiting for grading (`awaiting_review`), or the test changed "
                            "since the member read it (`quiz_changed`).")})
    def post(self, request, makerspace_id, pk):
        require_member_account(request.user)
        membership = _membership(request, makerspace_id)
        quiz = _quiz(membership, pk)
        data = QuizAttemptSubmitSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        attempt = attempts.submit_attempt(request.user, quiz, data.validated_data["answers"],
                                        data.validated_data.get("revision"))
        return Response(QuizAttemptMemberSerializer(attempt).data, status=201)
