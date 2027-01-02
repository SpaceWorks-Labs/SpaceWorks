"""Retired induction routes. Every request returns 410 certifications_retired."""

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.views import APIView
from apps.machines.retired import CertificationsRetired, RetiredCertificationView

from apps.admin_api.permissions import IsActiveStaff
from apps.openapi_errors import errors

class UpcomingInductionSerializer(serializers.Serializer):
    link_id = serializers.IntegerField()
    event_id = serializers.IntegerField()
    title = serializers.CharField()
    starts_at = serializers.DateTimeField()
    certification_type = serializers.IntegerField()
    certification_type_name = serializers.CharField()
    machine_type_id = serializers.IntegerField()


class UpcomingInductionsView(RetiredCertificationView, APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin machine induction"], summary="Upcoming induction events per machine type",
                   parameters=[OpenApiParameter("machine_type", int, required=False)],
                   responses={200: UpcomingInductionSerializer(many=True), **errors(401, 403, 404)})
    def get(self, request, makerspace_id):
        raise CertificationsRetired()
