"""A platform admin brings a source space back without the new server (decision 2269)."""

from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from apps.accounts.reauthentication import require_recent_reauth

from . import cutover
from .models_protocol import MigrationPairing
from .serializers_reopen import TypedNameSerializer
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
