"""Two ways a platform admin brings a source space back without the new server (decision 2269)."""

from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from apps.accounts.reauthentication import require_recent_reauth

from . import cutover, source_gate_reopen
from .models_protocol import MigrationPairing
from .serializers_reopen import EndPauseSerializer, SourcePauseSerializer, TypedNameSerializer
from .views_admission_export import MigrationAPIView
from .views_common import AUTH_ERRORS, CONFLICT, FIELD_ERRORS, NOT_FOUND, protocol_error


class SourceForceReopenView(MigrationAPIView):
    @extend_schema(
        tags=["Tenant migration"], summary="Reopen a moved space whose new server is gone for good",
        description="Needs a recent sign-in (403 `recent_reauth_required`) and the typed name of the space. "
                    "Nothing proves that the copy on the new server stays closed: if it does run, two copies live.",
        request=TypedNameSerializer,
        responses={204: None, 400: FIELD_ERRORS, 404: NOT_FOUND, 409: CONFLICT, **AUTH_ERRORS})
    def post(self, request, makerspace_id, pairing_id):
        require_recent_reauth(request)
        pair = get_object_or_404(MigrationPairing, pk=pairing_id)
        if pair.source_tenant_id != str(self.makerspace.pk):
            raise Http404()
        serializer = TypedNameSerializer(data=request.data, context={"makerspace": self.makerspace})
        serializer.is_valid(raise_exception=True)
        try:
            cutover.reopen_source_without_receipt(
                pairing=pair, makerspace=self.makerspace, actor=request.user)
        except Exception as exc:
            return protocol_error(exc)
        return Response(status=204)


class SourcePauseView(MigrationAPIView):
    @extend_schema(
        tags=["Tenant migration"], summary="Whether a move has paused this space, and whether the pause can end",
        responses={200: SourcePauseSerializer, 404: NOT_FOUND, **AUTH_ERRORS})
    def get(self, request, makerspace_id):
        return Response(SourcePauseSerializer(source_gate_reopen.pause_status(self.makerspace)).data)

    @extend_schema(
        tags=["Tenant migration"], summary="End the pause a move left on this space",
        description="Allowed when the pause has run out or the run that made it has finished. Needs a recent "
                    "sign-in (403 `recent_reauth_required`). Archives made before can no longer be used.",
        request=EndPauseSerializer,
        responses={200: SourcePauseSerializer, 400: FIELD_ERRORS, 404: NOT_FOUND, 409: CONFLICT, **AUTH_ERRORS})
    def post(self, request, makerspace_id):
        require_recent_reauth(request)
        serializer = EndPauseSerializer(data=request.data, context={"makerspace": self.makerspace})
        serializer.is_valid(raise_exception=True)
        try:
            source_gate_reopen.end_pause(
                self.makerspace, request.user, fencing_token=serializer.validated_data["fencing_token"])
        except Exception as exc:
            return protocol_error(exc)
        return Response(SourcePauseSerializer(source_gate_reopen.pause_status(self.makerspace)).data)
