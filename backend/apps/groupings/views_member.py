"""Decision 960: a member reads their OWN grouping values (read-only).

`GET /api/v1/member/makerspaces/<id>/my-groupings` -- the values the signed-in member holds in this space, limited to the
dimensions the join form asks (the ones the member chose themselves). Dimensions the space keeps for staff
(`ask_on_join` off) are private and never listed. 404 while `membership.groupings` is off, or for a person with no active
community membership here (the same answer as an unknown space, so nothing is enumerable).
"""
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.views_roles import ERRORS
from apps.groupings.models import MembershipGroupingValue
from apps.makerspaces.membership_features import membership_feature_on
from apps.makerspaces.servability import servable_queryset
from apps.makerspaces.models import Makerspace, MakerspaceMembership


class MyGroupingSerializer(serializers.Serializer):
    dimension_id = serializers.IntegerField()
    dimension = serializers.CharField()
    value_id = serializers.IntegerField()
    value = serializers.CharField()


class MyGroupingsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["Memberships"], summary="My grouping values in a makerspace", request=None,
                   responses={200: MyGroupingSerializer(many=True), **ERRORS})
    def get(self, request, makerspace_id):
        space = servable_queryset(Makerspace.objects.filter(pk=makerspace_id)).first()  # decision 1119: an archived space serves nothing
        membership = MakerspaceMembership.objects.filter(
            makerspace_id=makerspace_id, user=request.user, status="active").first() if space else None
        if space is None or membership is None or not membership_feature_on(space, "groupings"):
            raise Http404()
        rows = MembershipGroupingValue.objects.filter(
            membership=membership, dimension__ask_on_join=True, dimension__archived_at__isnull=True,
        ).select_related("dimension", "value").order_by("dimension__sort_order", "dimension_id")
        return Response([{"dimension_id": row.dimension_id, "dimension": row.dimension.name,
                          "value_id": row.value_id, "value": row.value.name} for row in rows])
