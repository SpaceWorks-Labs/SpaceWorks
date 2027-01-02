"""Staff collection and versioned commands for event-owned sponsor records."""

from django.shortcuts import get_object_or_404
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from .api_common import AdminView, page_schema, paginated
from .errors import ProgrammeError
from .serializers import ERRORS, CommandSerializer
from .sponsor_workflow import projection, save_sponsor, sponsors_for

IDEMPOTENCY = OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=True,
                               description="The operation UUID, matching operation_id when sent in a body. "
                                           "Reuse it for a retry of the same command.")


class SponsorUpdate(CommandSerializer):
    label = serializers.CharField(max_length=200, required=False)
    active = serializers.BooleanField(required=False)
    track_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=50, required=False)


class SponsorCreate(SponsorUpdate):
    label = serializers.CharField(max_length=200)


class SponsorRead(serializers.Serializer):
    id = serializers.IntegerField()
    event_id = serializers.IntegerField()
    version = serializers.IntegerField()
    label = serializers.CharField()
    active = serializers.BooleanField()
    track_ids = serializers.ListField(child=serializers.IntegerField())


@extend_schema(tags=["Admin events"])
class SponsorListView(AdminView):
    permission = None
    feature = None

    @extend_schema(summary="List event sponsors",
                   operation_id="adminEventSponsorsList", responses={200: page_schema("AdminEventSponsorPage", SponsorRead), **ERRORS})
    def get(self, request, pk):
        event = self.event(request, pk)
        return paginated(request, sponsors_for(event).order_by("label", "pk"), projection)

    @extend_schema(summary="Create an event sponsor", operation_id="adminEventSponsorCreate", parameters=[IDEMPOTENCY],
                   request=SponsorCreate, responses={201: SponsorRead, **ERRORS})
    def post(self, request, pk):
        event = self.event(request, pk)
        result = save_sponsor(event=event, actor=request.user, payload=self.input(request, SponsorCreate))
        return Response(result, status=201)


@extend_schema(tags=["Admin events"])
class SponsorDetailView(SponsorListView):
    http_method_names = ["get", "patch", "delete", "head", "options"]

    @extend_schema(summary="Read an event sponsor",
                   operation_id="adminEventSponsorGet", responses={200: SponsorRead, **ERRORS})
    def get(self, request, pk, sponsor_id):
        event = self.event(request, pk)
        return Response(projection(get_object_or_404(sponsors_for(event), pk=sponsor_id)))

    @extend_schema(summary="Update an event sponsor", operation_id="adminEventSponsorUpdate", parameters=[IDEMPOTENCY],
                   request=SponsorUpdate, responses={200: SponsorRead, **ERRORS})
    def patch(self, request, pk, sponsor_id):
        event = self.event(request, pk)
        return Response(save_sponsor(event=event, actor=request.user, sponsor_id=sponsor_id,
                                     payload=self.input(request, SponsorUpdate)))

    @extend_schema(summary="Delete an event sponsor", operation_id="adminEventSponsorDelete", parameters=[
        OpenApiParameter("expected_version", int, OpenApiParameter.QUERY, required=True,
                         description="The sponsor version shown in the console."),
        IDEMPOTENCY,
    ], responses={204: None, **ERRORS})
    def delete(self, request, pk, sponsor_id):
        event = self.event(request, pk)
        parsed = CommandSerializer(data={"expected_version": request.query_params.get("expected_version"),
                                         "operation_id": request.headers.get("Idempotency-Key")})
        if not parsed.is_valid():
            raise ProgrammeError("invalid_input", gettext("Provide the sponsor version and an idempotency key."),
                                 status=400, fields=parsed.errors)
        save_sponsor(event=event, actor=request.user, sponsor_id=sponsor_id, delete=True,
                     payload=parsed.validated_data)
        return Response(status=204)
