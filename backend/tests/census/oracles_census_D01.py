"""Explicit serializer projections which override ordinary DRF field errors.

These are code contracts, not exemptions: status, full error tree, stable code
and normalized values remain exact. No response under test chooses its oracle.
"""
from rest_framework.exceptions import NotFound, ValidationError


def stringified_keys(serializer):
    """Serializers whose to_internal_value persists canonical strings after ordinary UUID decoding."""
    from apps.events.certificates.serializers_layout import CertificateLayerSerializer
    from apps.inventory.kit_serializers import KitComponentSerializer, KitCountSerializer

    return {CertificateLayerSerializer: ("id", "resource_id"), KitComponentSerializer: ("key",),
            KitCountSerializer: ("key",)}.get(type(serializer), ())


def normalized_sample(field, value):
    """DRF typed decoding, not a call to the validator under test (decision 576)."""
    from decimal import Decimal
    from uuid import UUID
    from rest_framework import serializers as s
    if value is None:
        return None
    if isinstance(field, (s.ListSerializer, s.ListField)):
        return [normalized_sample(field.child, item) for item in value]
    if isinstance(field, s.Serializer):
        result = {}
        for name, item in value.items():
            child = field.fields[name]
            assert child.source != "*", "Flattened inputs need a semantic oracle"
            target = result
            for part in child.source_attrs[:-1]:
                target = target.setdefault(part, {})
            target[child.source_attrs[-1]] = normalized_sample(child, item)
        # DRF fills a declared default for every omitted writable field (Field.get_default), whatever the validators say.
        from rest_framework.fields import empty
        for name, child in field.fields.items():
            # A callable default is replayed only when it is a plain empty container factory (list/dict/...):
            # a clock/uuid factory has no independent expected value here (d01_omission owns uuid4).
            if name in value or child.read_only or child.default is empty or (
                    callable(child.default) and child.default not in {dict, list, str, set, tuple}):
                continue
            target = result
            for part in child.source_attrs[:-1]:
                target = target.setdefault(part, {})
            target.setdefault(child.source_attrs[-1], child.get_default())
        # serializers_layout.py (CertificateLayerSerializer) and kit_serializers.py
        # (KitComponentSerializer, KitCountSerializer) explicitly persist canonical strings.
        for key in stringified_keys(field):
            if key in result:
                result[key] = str(result[key])
        return result
    if isinstance(field, s.DictField):
        return {key: normalized_sample(field.child, item) for key, item in value.items()}
    if isinstance(field, s.DecimalField):
        return Decimal(str(value))
    if isinstance(field, s.UUIDField):
        return value if isinstance(value, UUID) else UUID(str(value))
    if isinstance(field, (s.DateTimeField, s.DateField, s.TimeField)) and _reemits_iso(field):
        # ReportViewStateSerializer.validate stores every date filter as ``isoformat()`` text.
        from django.utils import timezone
        with timezone.override("UTC"):
            typed = field.to_internal_value(value) if isinstance(value, str) else value
        return typed.isoformat()
    if isinstance(field, (s.DateTimeField, s.DateField, s.TimeField)) and isinstance(value, str):
        # DRF typed decoding of a textual instant; WindowSerializer.validate re-emits ISO text, so its own children stay text.
        from apps.events.contributions.serializers import WindowSerializer
        if not isinstance(getattr(field, "parent", None), WindowSerializer):
            from django.utils import timezone
            with timezone.override("UTC"):
                return field.to_internal_value(value)
    return value


def _reemits_iso(field):
    from apps.operations.serializers_report_views import ReportViewStateSerializer
    node = getattr(field, "parent", None)
    while node is not None:
        if isinstance(node, ReportViewStateSerializer):
            return True
        node = getattr(node, "parent", None)
    return False


def accepted_contract(root, path, value):
    from rest_framework import serializers as s
    from tests.census.inventory_census_D01 import writable_fields

    field = dict(writable_fields(root))[path]
    expected = normalized_sample(field, value)
    parent = root
    for part in path[:-1]:
        if isinstance(part, int):
            parent = parent.child if hasattr(parent, "child") else parent.child_relation
        elif isinstance(parent, s.DictField):
            parent = parent.child
        else:
            parent = parent.fields[part]
    if path and path[-1] in stringified_keys(parent):
        return str(expected)
    from apps.admin_api.serializers_membership_plans import ResolveRenewalCreditReviewSerializer
    if type(parent) is ResolveRenewalCreditReviewSerializer and path[-1] == "currency":
        return expected.lower()
    return expected


def refusal_contract(root, path, case, ordinary):
    from apps.bookings.serializers_arrival import BookingCredentialSerializer
    from apps.events.hackathons.admission_inputs import ApplicationInput
    from apps.events.hackathons.admission_errors import ProgrammeError
    from apps.events.staged_forms.serializers import StageCommand
    from apps.id_programmes.serializers import ImportCommitSerializer, ImportPreviewSerializer

    # serializers_arrival.py:13-17 deliberately conceals all malformed tokens.
    if type(root) is BookingCredentialSerializer:
        return NotFound, 404, "not_found", None
    # admission_inputs.py wraps field failures in a stable typed envelope.
    if isinstance(root, ApplicationInput):
        return ProgrammeError, 400, ordinary, "invalid_admission_input"
    # 1290 sweep: both CSV text decoders map the oversized content error to file/invalid; backend/apps/id_programmes/serializers.py:107-119
    if type(root) in (ImportPreviewSerializer, ImportCommitSerializer) and path == ("content",) and case.code == "max_length":
        return ValidationError, 400, {"file": "invalid"}, None
    # StageCommand.to_internal_value checks JSON type before DRF conversion.
    if isinstance(root, StageCommand) and len(path) == 1:
        from rest_framework import serializers as s
        field = root.fields[path[0]]
        if (isinstance(field, s.BooleanField) and type(case.value) is not bool or
                isinstance(field, s.IntegerField) and type(case.value) is not int):
            return ValidationError, 400, {"code": "invalid", "fields": ordinary}, "invalid_stage_command"
    return typed_protocol_refusal(root, path, ordinary)


def typed_protocol_refusal(root, path, ordinary):
    """Envelope checks that run BEFORE field decoding and raise a typed protocol error instead of the DRF field error."""
    name = type(root).__name__
    # space_pack_format.open_pack (called first by SpacePackSerializer.to_internal_value) refuses any other format/version.
    if name in {"PackImportSerializer", "PackProfileSerializer"} and path[-2:] in (("pack", "format"), ("pack", "version")):
        from apps.makerspaces.space_pack_format import PackError
        code = "unsupported_pack_version"
        return PackError, 400, {"code": code, "detail": code}, None
    # The checksum is bound to the pack's content: open_pack seals format+version+configuration and refuses ANY other
    # 64-character text (and every wrong length) with the same typed mismatch before field decoding.
    if name in {"PackImportSerializer", "PackProfileSerializer"} and path[-2:] == ("pack", "checksum"):
        from apps.makerspaces.space_pack_format import PackError
        code = "pack_checksum_mismatch"
        return PackError, 400, {"code": code, "detail": code}, None
    # ReplayEnvelopeSerializer.to_internal_value: unknown kind or any version other than 1.
    if name == "ReplayEnvelopeSerializer" and path in (("kind",), ("version",)):
        from apps.hardware_requests.replay_failures import ReplayFailure
        return ReplayFailure, 400, "unsupported_operation_version", "replay"
    if path and path[-1] == "join_url" and ordinary_leaf(ordinary, path) == ["invalid"]:
        # online_delivery.validate_join_url raises ValidationError({"join_url": msg}): the field's own key nests once more.
        return ValidationError, 400, nest_leaf(ordinary, path), None
    return ValidationError, 400, ordinary, None


def ordinary_leaf(tree, path):
    for part in path:
        tree = tree.get(part) if isinstance(tree, dict) else None
    return tree


def nest_leaf(tree, path):
    from copy import deepcopy
    result, node = deepcopy(tree), None
    node = result
    for part in path[:-1]:
        node = node[part]
    node[path[-1]] = {path[-1]: "invalid"}
    return result


def null_contract(root, path):
    from apps.events.serializers_website_content import WebsitePageFields
    from apps.makerspaces.public_page_contract import empty_document

    # WebsitePageFields.validate_editorial_document: None means empty document.
    if isinstance(root, WebsitePageFields) and path == ("editorial_document",):
        return empty_document("event")
    return None


def assert_refusal(error, expected, envelope):
    if envelope == "invalid_admission_input":
        # ProgrammeError intentionally preserves raw code/detail strings, so
        # APIException.get_codes() cannot be used on its entire body.
        from tests.census.inventory_census_D01 import error_codes
        assert set(error.detail) == {"code", "detail", "fields"}
        assert error.detail["code"] == envelope
        assert error.detail["detail"] == "Review the admission fields."
        assert error_codes(error.detail["fields"]) == expected
    elif envelope == "replay":
        assert error.code == expected
    else:
        assert error.get_codes() == expected, (error.get_codes(), expected)
        if envelope is not None:
            assert str(error.detail["code"]) == envelope
