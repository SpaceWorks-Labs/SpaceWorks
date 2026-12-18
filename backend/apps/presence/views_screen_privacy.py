"""A staff member's own display privacy in the addressed makerspace."""

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.staff_identity import staff_makerspace_ids
from apps.admin_api.permissions import IsActiveStaff
from apps.makerspaces.servability import servable_queryset

from .policy import require_enabled
from .privacy import screen_privacy, update_screen_privacy
from .schema import ERRORS
from .serializers import StrictSerializer
from apps.constants import PRIVATE_NO_STORE_HEADERS


class StaffScreenPrivacySerializer(StrictSerializer):
    hidden_from_screens = serializers.BooleanField()


class StaffScreenPrivacyView(APIView):
    permission_classes = [IsActiveStaff]

    def _space(self, request, makerspace_id):
        rows = servable_queryset().filter(pk__in=staff_makerspace_ids(request.user))
        space = get_object_or_404(rows, pk=makerspace_id)
        require_enabled(space)
        return space

    @extend_schema(tags=["Presence staff"], summary="Read my presence screen privacy in this space",
                   responses={200: StaffScreenPrivacySerializer, **ERRORS})
    def get(self, request, makerspace_id):
        space = self._space(request, makerspace_id)
        return Response({"hidden_from_screens": screen_privacy(request.user, space)},
                        headers=PRIVATE_NO_STORE_HEADERS)

    @extend_schema(tags=["Presence staff"], summary="Set my presence screen privacy in this space",
                   request=StaffScreenPrivacySerializer, responses={200: StaffScreenPrivacySerializer, **ERRORS})
    def patch(self, request, makerspace_id):
        space = self._space(request, makerspace_id)
        serializer = StaffScreenPrivacySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        hidden = update_screen_privacy(request.user, space, **serializer.validated_data)
        return Response({"hidden_from_screens": hidden})
