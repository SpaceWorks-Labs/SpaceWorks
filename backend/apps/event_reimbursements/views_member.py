"""Owner commands use canonical subjects; HTTP never mutates model state."""
from uuid import UUID
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, OpenApiParameter
from rest_framework.response import Response
from apps.payments.event_payouts.errors import require
from .http import PrivateView, body, member_event
from . import serializers as s, serializers_read as reads
from .api_schema import ERRORS, TAGS, IDEMPOTENCY
from . import request_workflow, award_workflow, claim_workflow
from .projections import member_summary, claim_detail
from .claim_models import ReimbursementClaim
from .request_models import GrantRequest
from .award_models import GrantAward


class ReimbursementView(PrivateView):
    @extend_schema(tags=TAGS, summary="Read my travel support", parameters=[OpenApiParameter("creation_operation_id", UUID)],
                   responses={200: reads.MemberSummary, **ERRORS})
    def get(self, request, makerspace_id, pk):
        event = member_event(request, pk, makerspace_id)
        if "creation_operation_id" in request.query_params:
            try:
                UUID(request.query_params["creation_operation_id"])
            except ValueError:
                require(False, "invalid_operation_id", status=400)
        return Response({**member_summary(event, request.user), "timezone_name": event.timezone_name})

    @extend_schema(tags=TAGS, summary="Create a travel support draft", parameters=IDEMPOTENCY, request=s.Command, responses={201: s.CommandResult, **ERRORS})
    def post(self, request, makerspace_id, pk):
        member_event(request, pk, makerspace_id)
        return Response(request_workflow.create_draft(event_id=pk, actor=request.user, request=request,
            data=body(request, s.Command)), status=201)


class RequestSubmitView(PrivateView):
    @extend_schema(tags=TAGS, summary="Submit a travel support request", parameters=IDEMPOTENCY, request=s.RequestSubmitCommand, responses={200: s.CommandResult, **ERRORS})
    def post(self, request, makerspace_id, pk):
        member_event(request, pk, makerspace_id)
        return Response(request_workflow.submit(event_id=pk, actor=request.user, request=request,
            data=body(request, s.RequestSubmitCommand)))


class RequestWithdrawView(PrivateView):
    @extend_schema(tags=TAGS, summary="Withdraw a travel support request", parameters=IDEMPOTENCY, request=s.Command, responses={200: s.CommandResult, **ERRORS})
    def post(self, request, makerspace_id, pk):
        member_event(request, pk, makerspace_id, owner_lookup=lambda event:
            GrantRequest.objects.filter(event=event, member=request.user).exists())
        return Response(request_workflow.withdraw(event_id=pk, actor=request.user, request=request, data=body(request, s.Command)))


class AwardAcceptView(PrivateView):
    @extend_schema(tags=TAGS, summary="Accept a travel support award", parameters=IDEMPOTENCY, request=s.AwardResponseCommand, responses={200: s.CommandResult, **ERRORS})
    def post(self, request, makerspace_id, pk):
        member_event(request, pk, makerspace_id, owner_lookup=lambda event:
            GrantAward.objects.filter(request__event=event, request__member=request.user).exists())
        return Response(award_workflow.respond(event_id=pk, actor=request.user, request=request,
            data=body(request, s.AwardResponseCommand), accept=True))


class AwardDeclineView(PrivateView):
    @extend_schema(tags=TAGS, summary="Decline a travel support award", parameters=IDEMPOTENCY, request=s.AwardResponseCommand, responses={200: s.CommandResult, **ERRORS})
    def post(self, request, makerspace_id, pk):
        member_event(request, pk, makerspace_id, owner_lookup=lambda event:
            GrantAward.objects.filter(request__event=event, request__member=request.user).exists())
        return Response(award_workflow.respond(event_id=pk, actor=request.user, request=request,
            data=body(request, s.AwardResponseCommand), accept=False))


class ClaimView(PrivateView):
    @extend_schema(tags=TAGS, summary="Read my reimbursement claim", responses={200: reads.ClaimFinanceDetail, **ERRORS})
    def get(self, request, makerspace_id, pk):
        event = member_event(request, pk, makerspace_id, owner_lookup=lambda event:
            ReimbursementClaim.objects.filter(event=event, member=request.user).exists())
        row = get_object_or_404(ReimbursementClaim, event=event, member=request.user)
        return Response(claim_detail(row, owner=True))

    @extend_schema(tags=TAGS, summary="Save a reimbursement claim draft", parameters=IDEMPOTENCY, request=s.ClaimDraftCommand, responses={200: s.CommandResult, **ERRORS})
    def put(self, request, makerspace_id, pk):
        # PUT also creates the first draft; its owner standing then comes from the award.
        member_event(request, pk, makerspace_id, owner_lookup=lambda event:
            ReimbursementClaim.objects.filter(event=event, member=request.user).exists()
            or GrantAward.objects.filter(request__event=event, request__member=request.user).exists())
        return Response(claim_workflow.save_draft(event_id=pk, actor=request.user, request=request,
            data=body(request, s.ClaimDraftCommand)))


class ClaimSubmitView(PrivateView):
    @extend_schema(tags=TAGS, summary="Submit a reimbursement claim", parameters=IDEMPOTENCY, request=s.ClaimSubmitCommand, responses={200: s.CommandResult, **ERRORS})
    def post(self, request, makerspace_id, pk):
        member_event(request, pk, makerspace_id, owner_lookup=lambda event:
            ReimbursementClaim.objects.filter(event=event, member=request.user).exists())
        return Response(claim_workflow.submit(event_id=pk, actor=request.user, request=request,
            data=body(request, s.ClaimSubmitCommand)))


class ClaimAppealView(PrivateView):
    @extend_schema(tags=TAGS, summary="Appeal a reimbursement decision", parameters=IDEMPOTENCY, request=s.ClaimAppealCommand, responses={200: s.CommandResult, **ERRORS})
    def post(self, request, makerspace_id, pk):
        member_event(request, pk, makerspace_id, owner_lookup=lambda event:
            ReimbursementClaim.objects.filter(event=event, member=request.user).exists())
        return Response(claim_workflow.appeal(event_id=pk, actor=request.user, request=request,
            data=body(request, s.ClaimAppealCommand)))
