"""Screening and finance dispatch have explicit, separately authorized variants."""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from apps.accounts.staff_identity import actor_ids_for
from .http import PrivateView, body, paginated, admin_event
from . import serializers as s, serializers_finance as f, serializers_read as reads
from .api_schema import ERRORS, TAGS, IDEMPOTENCY, REVIEW, CLAIM_DETAIL, REQUEST_PAGE, FINANCE
from . import programme_workflow, award_workflow, claim_workflow, direct_booking, pools, staff_claims
from . import serializers_hackmoney as hm
from .config_models import ReimbursementProgramme
from .request_models import GrantRequest
from .claim_models import ReimbursementClaim
from .projections import programme_detail, request_detail, claim_detail
from .person_scope import narrow, require_budget, sees_pool
from .queue_filters import CLAIM_QUEUE_STATES, REQUEST_QUEUE_STATES, filtered, state_parameter


def _budget_event(request, pk):
    event, _ = admin_event(request, pk, finance_only=True)
    require_budget(request.user, event)
    return event


class ProgrammeView(PrivateView):
    @extend_schema(tags=TAGS, summary="Read reimbursement programme", description=FINANCE, responses={200: reads.ProgrammeFinanceDetail, **ERRORS})
    def get(self, request, pk):
        event = _budget_event(request, pk)
        return Response(programme_detail(ReimbursementProgramme.objects.filter(event=event).first(), finance=True))

    @extend_schema(tags=TAGS, summary="Create reimbursement programme", description=FINANCE, parameters=IDEMPOTENCY, request=f.ProgrammeCreateOrGetCommand,
                   responses={200: s.CommandResult, 201: s.CommandResult, **ERRORS})
    def post(self, request, pk):
        _budget_event(request, pk)
        value = programme_workflow.create_or_get(request=request, event_id=pk, data=body(request, f.ProgrammeCreateOrGetCommand))
        return Response(value, status=201 if value["created"] else 200)

    @extend_schema(tags=TAGS, summary="Update reimbursement programme", description=FINANCE, parameters=IDEMPOTENCY, request=f.ProgrammeFinanceCommand,
                   responses={200: s.CommandResult, **ERRORS})
    def patch(self, request, pk):
        _budget_event(request, pk)
        return Response(programme_workflow.configure(request=request, event_id=pk, data=body(request, f.ProgrammeFinanceCommand)))


def _visible_requests(request, event, finance):
    return narrow(GrantRequest.objects.filter(event=event), request.user, event, finance)


def _visible_claims(request, event, finance):
    rows = narrow(ReimbursementClaim.objects.filter(event=event), request.user, event, finance)
    return rows if finance else rows.exclude(state__in=("draft", "open"))


class RequestListView(PrivateView):
    @extend_schema(tags=TAGS, summary="List travel support requests", parameters=[state_parameter(REQUEST_QUEUE_STATES)], responses={200: REQUEST_PAGE, **ERRORS})
    def get(self, request, pk):
        event, finance = admin_event(request, pk)
        rows, counts = filtered(request, _visible_requests(request, event, finance).exclude(state="draft")
            .order_by("submitted_at", "pk"), REQUEST_QUEUE_STATES)
        own_ids, pool = actor_ids_for(request.user), sees_pool(request.user, event, finance)
        response = paginated(request, rows, lambda row: request_detail(
            row, sensitive=finance, screening=True, own_ids=own_ids, pool_amount=pool))
        response.data["state_counts"] = counts
        return response


class AwardDecisionView(PrivateView):
    @extend_schema(tags=TAGS, summary="Decide a travel support request", parameters=IDEMPOTENCY, request=f.AwardDecisionCommand, responses={200: s.CommandResult, **ERRORS})
    def post(self, request, pk, request_id):
        event, finance = admin_event(request, pk)
        get_object_or_404(_visible_requests(request, event, finance), pk=request_id)
        return Response(award_workflow.decide(request=request, event_id=pk, request_id=request_id,
            data=body(request, f.AwardDecisionCommand)))


class ClaimListView(PrivateView):
    @extend_schema(tags=TAGS, summary="List reimbursement claims", parameters=[state_parameter(CLAIM_QUEUE_STATES)], responses={200: reads.ClaimPage, **ERRORS})
    def get(self, request, pk):
        event, finance = admin_event(request, pk)
        rows, counts = filtered(request, _visible_claims(request, event, finance).exclude(state__in=("draft", "open"))
            .order_by("submitted_at", "pk"), CLAIM_QUEUE_STATES)
        own_ids = actor_ids_for(request.user)
        response = paginated(request, rows, lambda row: claim_detail(row, finance=finance, detail=False, own_ids=own_ids))
        response.data["state_counts"] = counts
        return response


class ClaimDetailView(PrivateView):
    @extend_schema(tags=TAGS, summary="Read a reimbursement claim", responses={200: CLAIM_DETAIL, **ERRORS})
    def get(self, request, pk, claim_id):
        event, finance = admin_event(request, pk)
        row = get_object_or_404(_visible_claims(request, event, finance), pk=claim_id)
        return Response(claim_detail(row, finance=finance, own_ids=actor_ids_for(request.user)))


class ClaimReviewView(PrivateView):
    @extend_schema(tags=TAGS, summary="Review a reimbursement claim", description=FINANCE + " Recommendations require review_reimbursements.",
        parameters=IDEMPOTENCY, request=REVIEW, responses={200: s.CommandResult, **ERRORS})
    def post(self, request, pk, claim_id):
        event, finance = admin_event(request, pk)
        get_object_or_404(_visible_claims(request, event, finance), pk=claim_id)
        data = body(request, f.ClaimReviewCommand)
        if data["mode"] == "recommend":
            return Response(claim_workflow.recommend(event_id=pk, actor=request.user, request=request, claim_id=claim_id, data=data))
        return Response(claim_workflow.decide(request=request, event_id=pk, claim_id=claim_id, data=data))


class ClaimExtendView(PrivateView):
    @extend_schema(tags=TAGS, summary="Extend a claim deadline", description=FINANCE, parameters=IDEMPOTENCY, request=f.ClaimDeadlineCommand,
                   responses={200: s.CommandResult, **ERRORS})
    def post(self, request, pk, claim_id):
        event, finance = admin_event(request, pk, finance_only=True, retained_finance=True)
        get_object_or_404(_visible_claims(request, event, finance), pk=claim_id)
        return Response(claim_workflow.extend(request=request, event_id=pk, claim_id=claim_id, data=body(request, f.ClaimDeadlineCommand)))


class AttendanceAttestView(PrivateView):
    @extend_schema(tags=TAGS, summary="Attest claim attendance", description=FINANCE, parameters=IDEMPOTENCY, request=f.AttendanceAttestationCommand,
                   responses={201: s.CommandResult, **ERRORS})
    def post(self, request, pk, claim_id):
        event, finance = admin_event(request, pk, finance_only=True)
        get_object_or_404(_visible_claims(request, event, finance), pk=claim_id)
        return Response(claim_workflow.attest(request=request, event_id=pk, claim_id=claim_id,
            data=body(request, f.AttendanceAttestationCommand)), status=201)


class ReceiptOverrideView(PrivateView):
    @extend_schema(tags=TAGS, summary="Override receipt allocations", description=FINANCE, parameters=IDEMPOTENCY, request=f.ReceiptAllocationOverrideCommand,
                   responses={201: s.CommandResult, **ERRORS})
    def post(self, request, pk, claim_id):
        event, finance = admin_event(request, pk, finance_only=True)
        get_object_or_404(_visible_claims(request, event, finance), pk=claim_id)
        return Response(claim_workflow.receipt_override(request=request, event_id=pk, claim_id=claim_id,
            data=body(request, f.ReceiptAllocationOverrideCommand)), status=201)


class CorrectDecisionView(PrivateView):
    @extend_schema(tags=TAGS, summary="Correct a claim decision", description=FINANCE, parameters=IDEMPOTENCY, request=f.CorrectClaimDecisionCommand,
                   responses={200: s.CommandResult, **ERRORS})
    def post(self, request, pk, claim_id):
        event, finance = admin_event(request, pk, finance_only=True)
        get_object_or_404(_visible_claims(request, event, finance), pk=claim_id)
        return Response(claim_workflow.decide(request=request, event_id=pk, claim_id=claim_id,
            data=body(request, f.CorrectClaimDecisionCommand), correction=True))


class CrewPoolView(PrivateView):
    """Hack-money G14: finance adds the one crew pool, funded in the same transaction."""
    @extend_schema(tags=TAGS, summary="Create a crew budget pool", description=FINANCE + " 409 crew_pool_exists; 404 feature_disabled when events.crew_claims is off.",
                   parameters=IDEMPOTENCY, request=hm.CrewPoolCommand, responses={201: s.CommandResult, **ERRORS})
    def post(self, request, pk):
        _budget_event(request, pk)
        return Response(pools.create_crew_pool(request=request, event_id=pk, data=body(request, hm.CrewPoolCommand)),
                        status=201)


class DirectBookingView(PrivateView):
    """Hack-money G12: record travel the organiser booked; commits the pool and writes a ledger expense."""
    @extend_schema(tags=TAGS, summary="Record organiser-booked travel", description=FINANCE + " Never sends money: the space already paid the vendor.",
                   parameters=IDEMPOTENCY, request=hm.DirectBookingCommand, responses={200: s.CommandResult, **ERRORS})
    def post(self, request, pk, request_id):
        event, finance = admin_event(request, pk, finance_only=True)
        get_object_or_404(_visible_requests(request, event, finance), pk=request_id)
        return Response(direct_booking.record(request=request, event_id=pk, request_id=request_id,
                                              data=body(request, hm.DirectBookingCommand)))


class DirectBookingCancelView(PrivateView):
    """Hack-money G12: void the booking's ledger expense and release its committed budget."""
    @extend_schema(tags=TAGS, summary="Cancel organiser-booked travel", description=FINANCE, parameters=IDEMPOTENCY, request=hm.DirectBookingCancelCommand,
                   responses={200: s.CommandResult, **ERRORS})
    def post(self, request, pk, request_id):
        event, finance = admin_event(request, pk, finance_only=True)
        get_object_or_404(_visible_requests(request, event, finance), pk=request_id)
        return Response(direct_booking.cancel(request=request, event_id=pk, request_id=request_id,
                                              data=body(request, hm.DirectBookingCancelCommand)))


class StaffClaimView(PrivateView):
    """Parity C17: staff file a travel claim for themselves or for a speaker or volunteer."""
    @extend_schema(tags=TAGS, summary="Read what the staff claim form needs",
                   description="The currency and categories a claim may use, without any budget amount. Same access as "
                               "filing; 404 feature_disabled when events.staff_claims is off.",
                   responses={200: reads.StaffClaimSettings, **ERRORS})
    def get(self, request, pk):
        event, _finance = admin_event(request, pk)
        return Response(staff_claims.claim_settings(event))

    @extend_schema(tags=TAGS, summary="File an expense claim for staff", parameters=IDEMPOTENCY, request=hm.StaffClaimCommand,
                   description="Host VIEW_FINANCE or the review_reimbursements grant, in the browser or on the staff member's own "
                               "phone (403 full_session_required for access tokens and connected apps). "
                               "The claim becomes a `kind=staff` request funded from the event's pool (crew pool when "
                               "there is one); 409 budget_exhausted when the pool cannot cover it, 409 "
                               "staff_claim_registration_required when the person has no live registration, 404 "
                               "feature_disabled when events.staff_claims is off.",
                   responses={201: s.CommandResult, **ERRORS})
    def post(self, request, pk):
        admin_event(request, pk)
        return Response(staff_claims.file_claim(request=request, event_id=pk, data=body(request, hm.StaffClaimCommand)),
                        status=201)
