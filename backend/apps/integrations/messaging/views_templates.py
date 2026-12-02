"""Tenant-owned approved template bindings; platform bindings stay in /control/."""
from django.db import IntegrityError
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import APIException
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django.utils.translation import gettext_lazy
from apps.integrations.models import WhatsAppTemplateBinding
from apps.openapi_errors import errors
from .projections import PROJECTION_KEYS
from .serializers import MessagingCatalogEntrySerializer, WhatsAppBindingSerializer, WhatsAppBindingPageSerializer
from .templates import WHATSAPP_LANGUAGES, save_binding
from .views_settings import staff_space


class BindingConflict(APIException):
    status_code = 409
    default_detail = {"code": "binding_exists", "detail": gettext_lazy("This event and audience already has a binding.")}


def _save(actor, space, values, pk=None):
    try:
        return save_binding(actor, space, values, pk)
    except IntegrityError as exc:
        raise BindingConflict() from exc


class WhatsAppTemplateListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["Messaging"], responses={200: WhatsAppBindingPageSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id)
        paginator = PageNumberPagination()
        paginator.page_size = 24
        rows = WhatsAppTemplateBinding.objects.filter(makerspace=space).order_by("pk")
        return paginator.get_paginated_response(WhatsAppBindingSerializer(paginator.paginate_queryset(rows, request), many=True).data)

    @extend_schema(tags=["Messaging"], request=WhatsAppBindingSerializer,
                   responses={201: WhatsAppBindingSerializer, **errors(400, 401, 403, 404, 409, 410, 423, 503)})
    def post(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id)
        serializer = WhatsAppBindingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = _save(request.user, space, serializer.validated_data)
        return Response(WhatsAppBindingSerializer(row).data, status=201)


class WhatsAppTemplateDetailView(APIView):
    """Decision 1129(c): PATCH and DELETE called a retired writer (`deny_legacy_write`) that always raised, so they are removed and
    answer 405. Template bindings are managed in /control/; there is no tenant-facing read of one binding either, so the route
    declares no method."""
    permission_classes = [IsAuthenticated]


class WhatsAppTemplateCatalogView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["Messaging"], responses={200: MessagingCatalogEntrySerializer(many=True), **errors(401, 403, 404)})
    def get(self, request, makerspace_id):
        staff_space(request.user, makerspace_id)
        return Response([{"feature": feature, "event": event, "audience": audience,
                          "allowed_projection_keys": keys, "supported_languages": WHATSAPP_LANGUAGES}
                         for (feature, event, audience), keys in sorted(PROJECTION_KEYS.items())])
