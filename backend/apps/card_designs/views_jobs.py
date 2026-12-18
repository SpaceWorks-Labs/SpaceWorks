"""Card jobs for a space's member cards, and reading/cancelling/downloading any card job.

Programme and event scopes queue through their own apps' routes with the same service;
reading a job is requester-only (plus the superadmin, who needs a PII window for files).
"""
from datetime import timedelta

from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.evidence.responses import storage_unavailable_response
from apps.evidence.storage import StorageUnavailable
from apps.openapi_errors import errors

from . import job_targets_filter, jobs
from .authority import space_for
from .models import CardJob
from .serializers import CardJobCreateSerializer, CardJobLinkSerializer, CardJobSerializer

TAGS = ["Card jobs"]


def member_card_query(space, values, *, actor=None):
    from apps.makerspaces.models import MemberCard
    rows = MemberCard.objects.filter(makerspace=space)
    if actor is not None:
        rows = job_targets_filter.narrow_cards(rows, actor, space.pk)
    if values.get("status", "active") == "active":
        rows = rows.filter(revoked_at__isnull=True, membership__isnull=False)
    if "card_ids" in values:
        rows = rows.filter(pk__in=values["card_ids"])
    term_filters = {}
    if values.get("plan_id"):
        term_filters["membership__terms__plan_id"] = values["plan_id"]
    if values.get("expiring_within_days"):
        term_filters["membership__terms__ends_at__lte"] = timezone.now() + timedelta(days=values["expiring_within_days"])
    if term_filters:
        rows = rows.filter(membership__terms__status="active", **term_filters)
    return rows.order_by("card_number").values_list("pk", flat=True).distinct()


def member_card_targets(space, values, *, actor=None):
    return list(member_card_query(space, values, actor=actor))


def job_params(values):
    if values.get("kind") == "email":
        params = {"explicit": False}
    else:
        params = {"paper": values.get("paper", "a4"), "order": values.get("order", "duplex"),
                  "crop_marks": values.get("crop_marks", True)}
    if values.get("status") == "all" and not values.get("filter"):
        params["include_revoked"] = True
    return params


class MemberCardJobListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="List my card jobs in this space", request=None,
                   responses={200: CardJobSerializer(many=True), **errors(400, 401, 403, 404)})
    def get(self, request, makerspace_id):
        space = space_for(request.user, makerspace_id)
        rows = CardJob.objects.filter(makerspace=space, scope="member_cards",
                                      requested_by=request.user).order_by("-created_at")[:20]
        return Response(CardJobSerializer([job for job in rows if jobs.visible_to(request.user, job)], many=True).data)

    @extend_schema(tags=TAGS, summary="Queue a bulk job: print sheets, one PDF per person, a ZIP, or emails",
                   description="Runs as a Celery job in chunks; poll its progress. Audited.",
                   request=CardJobCreateSerializer,
                   responses={201: CardJobSerializer, 200: CardJobSerializer, **errors(400, 401, 403, 404)})
    def post(self, request, makerspace_id):
        space = space_for(request.user, makerspace_id)
        data = CardJobCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        params = job_params(values)
        design_revision = space.card_designs.filter(domain="member_cards").values_list("published_revision", flat=True)
        ids = (job_targets_filter.resolve_query(request.user, space, values["filter"])
               if values.get("filter") else member_card_query(space, values, actor=request.user))
        targets = jobs.select_targets(request.user, space, values["kind"], ids)
        job, created = jobs.enqueue(request.user, space, values["kind"], scope="member_cards",
                                    targets=targets, params=params, revision=list(design_revision))
        return Response(CardJobSerializer(job).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class CardJobDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Read a card job's progress", request=None,
                   responses={200: CardJobSerializer, **errors(401, 404)})
    def get(self, request, pk):
        return Response(CardJobSerializer(jobs.get_any(request.user, pk)).data)


class CardJobCancelView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Cancel a card job", request=None,
                   responses={200: CardJobSerializer, **errors(401, 404)})
    def post(self, request, pk):
        return Response(CardJobSerializer(jobs.cancel(request.user, jobs.get_any(request.user, pk))).data)


class CardJobResultView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="A short-lived signed link to the job's file (requester only)", request=None,
                   responses={200: CardJobLinkSerializer, **errors(400, 401, 403, 404, 503)})
    def get(self, request, pk):
        try:
            url = jobs.result_link(request.user, pk)
        except StorageUnavailable:
            return storage_unavailable_response()
        response = Response({"url": url})
        response["Cache-Control"] = "no-store"
        return response
