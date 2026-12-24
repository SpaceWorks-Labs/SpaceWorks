"""A space's chat message templates in the web superadmin console (#190, parity with /control/).

One body per (feature, event), shared by every chat channel (Telegram, Slack, ...). The
same validation as the /control/ form (``validate_chat_template_string``: a known event and
a template that renders against its sample context). Removing a row returns that event to
the built-in text. Every change is audited.
"""

from django.utils.translation import gettext
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
from apps.admin_api.permissions import IsActiveSuperAdmin
from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.integrations.chat_templates import chat_template_choices, validate_chat_template_string
from apps.integrations.models_chat_templates import ChatTemplate
from apps.makerspaces.models import Makerspace
from apps.openapi_errors import errors

TAGS = ["Platform messaging"]


class ChatTemplateSerializer(serializers.ModelSerializer):
    problem = serializers.SerializerMethodField(
        help_text="Why this stored template cannot be used, so the built-in text is sent instead; empty when it works.")

    class Meta:
        model = ChatTemplate
        fields = ("id", "feature", "event", "text_body", "is_active", "updated_at", "problem")
        read_only_fields = ("id", "updated_at")
        extra_kwargs = {"text_body": {"max_length": 10000}}

    def get_problem(self, row) -> str:
        # Decision 2227: a row saved before the allowed list existed is skipped when sending; say so here.
        try:
            validate_chat_template_string(row.feature, row.event, row.text_body)
        except DjangoValidationError as exc:
            return " ".join(exc.messages)
        return ""

    def validate(self, attrs):
        feature = attrs.get("feature", getattr(self.instance, "feature", None))
        event = attrs.get("event", getattr(self.instance, "event", None))
        try:
            validate_chat_template_string(feature, event, attrs.get("text_body", getattr(self.instance, "text_body", "")))
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"text_body": exc.messages}) from None
        space = self.context["makerspace"]
        clash = ChatTemplate.objects.filter(makerspace=space, feature=feature, event=event)
        if self.instance is not None:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError({"event": gettext("This event already has a template here.")})
        return attrs


class ChatTemplateChoiceSerializer(serializers.Serializer):
    feature = serializers.CharField()
    event = serializers.CharField()


class ChatTemplatePageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = ChatTemplateSerializer(many=True)
    choices = ChatTemplateChoiceSerializer(many=True, help_text="Every feature and event a template may be written for.")


class ChatTemplateListBase(GenericAPIView):
    """Shared with the Space Manager editor (``views_space_chat_templates``); ``_space`` decides who may."""

    serializer_class = ChatTemplateSerializer

    def _space(self, request, makerspace_id):
        return get_object_or_404(Makerspace, pk=makerspace_id)

    @extend_schema(operation_id="api_v1_admin_platform_spaces_chat_templates_list",
                   tags=TAGS, summary="List a space's chat message templates",
                   responses={200: ChatTemplatePageSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id):
        space = self._space(request, makerspace_id)
        page = self.paginate_queryset(ChatTemplate.objects.filter(makerspace=space))
        response = self.get_paginated_response(ChatTemplateSerializer(page, many=True).data)
        response.data["choices"] = chat_template_choices()
        return response

    @extend_schema(tags=TAGS, summary="Add a chat message template for one event",
                   request=ChatTemplateSerializer, responses={201: ChatTemplateSerializer, **errors(400, 401, 403, 404)})
    @transaction.atomic
    def post(self, request, makerspace_id):
        space = self._space(request, makerspace_id)
        lock_makerspaces((space.pk,), role="write", serialize=True)
        body = ChatTemplateSerializer(data=request.data, context={"makerspace": space})
        body.is_valid(raise_exception=True)
        row = body.save(makerspace=space, updated_by=request.user)
        audit.record(request.user, "chat_template.saved", makerspace=row.makerspace, target=row,
                     meta={"via": "console", "feature": row.feature, "event": row.event})
        return Response(ChatTemplateSerializer(row).data, status=status.HTTP_201_CREATED)


class ChatTemplateListCreateView(RecentReauthenticationMixin, ChatTemplateListBase):
    permission_classes = [IsActiveSuperAdmin]


class ChatTemplateDetailBase(APIView):
    def _space(self, request, makerspace_id):
        return get_object_or_404(Makerspace, pk=makerspace_id)

    @extend_schema(tags=TAGS, summary="Change a chat message template", request=ChatTemplateSerializer,
                   responses={200: ChatTemplateSerializer, **errors(400, 401, 403, 404)})
    @transaction.atomic
    def patch(self, request, makerspace_id, pk):
        space = self._space(request, makerspace_id)
        lock_makerspaces((space.pk,), role="write", serialize=True)
        row = get_object_or_404(ChatTemplate.objects.select_related("makerspace"), pk=pk, makerspace=space)
        body = ChatTemplateSerializer(row, data=request.data, partial=True, context={"makerspace": space})
        body.is_valid(raise_exception=True)
        row = body.save(updated_by=request.user)
        audit.record(request.user, "chat_template.saved", makerspace=row.makerspace, target=row,
                     meta={"via": "console", "feature": row.feature, "event": row.event})
        return Response(ChatTemplateSerializer(row).data)

    @extend_schema(request=None, tags=TAGS, summary="Remove a chat template (the event goes back to the built-in text)",
                   responses={204: None, **errors(401, 403, 404)})
    @transaction.atomic
    def delete(self, request, makerspace_id, pk):
        space = self._space(request, makerspace_id)
        lock_makerspaces((space.pk,), role="write", serialize=True)
        row = get_object_or_404(ChatTemplate.objects.select_related("makerspace"), pk=pk, makerspace=space)
        audit.record(request.user, "chat_template.deleted", makerspace=row.makerspace, target=row,
                     meta={"via": "console", "feature": row.feature, "event": row.event})
        row.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ChatTemplateDetailView(RecentReauthenticationMixin, ChatTemplateDetailBase):
    permission_classes = [IsActiveSuperAdmin]
