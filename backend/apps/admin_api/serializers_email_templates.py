"""Serializers for the email-template surfaces.

A neutral leaf: it imports the registry validator and nothing from the view modules, so
both `views_email_templates_space` and `views_email_templates_types` can depend on it
without the submodules ever depending on each other -- the barrel-split cycle that bit
`procurement/views_items_export.py`. Extracted from `views_email_templates_common.py` to
keep that module under the ~300-line ceiling.
"""

from collections.abc import Mapping

import hashlib
import json
import logging
import time

from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.translation import get_language
from rest_framework import serializers

from apps.integrations.email_templates_registry import validate_email_template_strings


logger = logging.getLogger(__name__)
# One list request spends at most this long on rows it has not checked before (B13-r3 F2).
LIST_CHECK_SECONDS = 2.0
CACHE_SECONDS = 86400


def template_problem(row, *, deadline=None):
    """Why sending skips this stored template and uses the built-in text; "" when it is used.

    The answer is cached by the text itself, so a changed template is checked again. ``None`` means
    not checked: there was no cached answer and ``deadline`` had passed. It does not mean it works.
    """
    if row is None:
        return ""
    strings = (row.stream, row.audience, row.key, row.subject, row.text_body, row.html_body)
    key = "email-template-problem:" + hashlib.sha256(
        json.dumps([get_language(), *strings]).encode()).hexdigest()
    try:
        known = cache.get(key)
    except Exception:  # A cache outage costs time, never the screen.
        logger.warning("email_template_check_cache_read_failed", exc_info=True)
        known = None
    if known is not None:
        return known
    if deadline is not None and time.monotonic() >= deadline:
        return None
    try:
        validate_email_template_strings(*strings)
        problem = ""
    except DjangoValidationError as exc:
        problem = " ".join(str(message) for message in exc.messages)
    try:
        cache.set(key, problem, CACHE_SECONDS)
    except Exception:
        logger.warning("email_template_check_cache_write_failed", exc_info=True)
    return problem


class MachineTypeOptionSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)
    is_overridden = serializers.BooleanField(read_only=True)
    problem = serializers.CharField(read_only=True, allow_null=True)


class EmailTemplateDetailSerializer(serializers.Serializer):
    stream = serializers.CharField(read_only=True)
    audience = serializers.CharField(read_only=True)
    key = serializers.CharField(read_only=True)
    label = serializers.CharField(read_only=True)
    description = serializers.CharField(read_only=True)
    fields = serializers.ListField(child=serializers.DictField(), read_only=True)
    subject = serializers.CharField(read_only=True)
    text_body = serializers.CharField(read_only=True)
    html_body = serializers.CharField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)
    is_overridden = serializers.BooleanField(read_only=True)
    default_subject = serializers.CharField(read_only=True)
    default_text = serializers.CharField(read_only=True)
    default_html = serializers.CharField(read_only=True)
    problem = serializers.CharField(read_only=True)


class EmailTemplateListItemSerializer(serializers.Serializer):
    stream = serializers.CharField(read_only=True)
    audience = serializers.CharField(read_only=True)
    key = serializers.CharField(read_only=True)
    label = serializers.CharField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)
    is_overridden = serializers.BooleanField(read_only=True)
    problem = serializers.CharField(read_only=True, allow_null=True)
    can_edit_space_default = serializers.BooleanField(read_only=True)
    overridable_types = MachineTypeOptionSerializer(many=True, read_only=True)


def with_stored_text(data, current):
    """A save may hold only the changed fields (screens-04-r3): the others stay as the editor showed them."""
    if not isinstance(data, Mapping):
        return data
    return {**{key: current[key] for key in ("subject", "text_body", "html_body", "is_active")}, **{key: data[key] for key in data}}


class EmailTemplateUpdateSerializer(serializers.Serializer):
    subject = serializers.CharField(allow_blank=True, max_length=200)
    text_body = serializers.CharField(allow_blank=True, max_length=50000)
    html_body = serializers.CharField(allow_blank=True, max_length=200000)
    is_active = serializers.BooleanField()

    def validate(self, attrs):
        try:
            validate_email_template_strings(
                self.context["stream"], self.context["audience"], self.context["key"],
                attrs["subject"], attrs["text_body"], attrs["html_body"],
            )
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return attrs


class EmailTemplatePreviewRequestSerializer(serializers.Serializer):
    stream = serializers.CharField(max_length=64)
    audience = serializers.CharField(max_length=64)
    key = serializers.CharField(max_length=64)
    machine_type_id = serializers.IntegerField(required=False, min_value=1, max_value=9223372036854775807)
    subject = serializers.CharField(allow_blank=True, max_length=200)
    text_body = serializers.CharField(allow_blank=True, max_length=50000)
    html_body = serializers.CharField(allow_blank=True, max_length=200000)

    def validate(self, attrs):
        try:
            validate_email_template_strings(
                attrs["stream"], attrs["audience"], attrs["key"], attrs["subject"],
                attrs["text_body"], attrs["html_body"],
            )
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return attrs


class EmailTemplatePreviewResponseSerializer(serializers.Serializer):
    subject = serializers.CharField(read_only=True)
    text_body = serializers.CharField(read_only=True)
    html_body = serializers.CharField(read_only=True)


class EmailTemplateErrorSerializer(serializers.Serializer):
    """Typed permission/service refusals plus DRF field-keyed boundary validation."""

    detail = serializers.CharField(required=False)
    code = serializers.CharField(required=False)
    module = serializers.CharField(required=False)
    non_field_errors = serializers.ListField(child=serializers.CharField(), required=False)
    subject = serializers.ListField(child=serializers.CharField(), required=False)
    text_body = serializers.ListField(child=serializers.CharField(), required=False)
    html_body = serializers.ListField(child=serializers.CharField(), required=False)
