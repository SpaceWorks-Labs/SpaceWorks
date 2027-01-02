"""D01 round 2 domain fixtures: the custom field types round 1 left open (one entry per class).

Same contract as ``d01_domain_fields``: ``base`` is the standard DRF type whose declared-limit logic applies
(or None when the entry is self-contained), and every audited decoder/class is pinned by source fingerprint.
Plain JSON subclasses carry their size bound as ``default_validators`` (``MaxItemsValidator``), so pinning
the class pins the bound.
"""
from datetime import UTC, datetime

from rest_framework import serializers as s

from tests.census.adapters.d01_domain_fields import SKIP, Domain, relation_cases

MAX_KEYS = 50  # events CertificateParametersField default_validators bound


def _boundary(*args, **kwargs):
    from tests.census.boundaries_census_D01 import Boundary
    return Boundary(*args, **kwargs)


def safe_integer_cases(field, world):
    import sys
    top = sys.modules[type(field).__module__].MAX_SAFE_JSON_INTEGER
    low = field.minimum
    return (_boundary("safe:min", low), _boundary("safe:max", top), _boundary("safe:below", low - 1, "invalid"),
            _boundary("safe:above", top + 1, "invalid"), _boundary("safe:string", "1", "invalid"),
            _boundary("safe:bool", True, "invalid"), _boundary("safe:float", 1.0, "invalid"))


def literal_boolean_cases(field, world):
    # to_internal_value: type(data) is not bool -> fail("invalid"), so 1 and "true" are refused.
    return (_boundary("literal:false", False), _boundary("literal:true", True),
            _boundary("literal:int", 1, "invalid"), _boundary("literal:string", "true", "invalid"))


def aware_datetime_cases(field, world):
    return (_boundary("aware:utc", datetime(2030, 1, 1, tzinfo=UTC)),
            _boundary("aware:naive", datetime(2030, 1, 1), "invalid"),
            _boundary("aware:naive_text", "2030-01-01T00:00:00", "invalid"),
            _boundary("aware:garbage", "not-a-date", "invalid"))


def clamped_cases(field, world):
    low, high = field.low, field.high
    # clamp(): out-of-range finite numbers are pulled to the nearest bound, never refused.
    return (_boundary("clamp:low", low, expected=low), _boundary("clamp:high", high, expected=high),
            _boundary("clamp:below", low - 1, expected=low), _boundary("clamp:above", high + 1, expected=high),
            _boundary("clamp:string", "1", "invalid"), _boundary("clamp:bool", True, "invalid"),
            _boundary("clamp:nan", float("nan"), "invalid"))


def certificate_parameters_cases(field, world):
    # A version 3 document passes through the field; the parent's validate_parameters then runs the Studio engine, so
    # the accepted case is a real built-in certificate design (decoded to its normalised form). The size bound is the
    # field's default_validators and is decoded by the field alone, exactly like the generic JSON size cases.
    from copy import deepcopy

    def normalised():
        from apps.card_designs.default_templates import build_certificate
        from apps.events.certificate_templates import normalize_certificate_template
        return normalize_certificate_template(deepcopy(build_certificate("cert_laurel")))

    def design():
        from apps.card_designs.default_templates import build_certificate
        return build_certificate("cert_laurel")

    room = {f"k{index}": 0 for index in range(MAX_KEYS - 1)}
    return (_boundary("params:v3", design(), expected=normalised),
            _boundary("params:max", {"version": 3, **room}, field_only=True),
            _boundary("params:over", {"version": 3, **room, "extra": 0}, "max_length", field_only=True))


def _distinct(field, size):
    keys = [choice for choice in field.child.choices]
    return keys[:size] if size <= len(keys) else SKIP


def key_list_cases(field, world):
    first = next(iter(field.child.choices))
    return (_boundary("keys:duplicate", [first, first], "invalid"),)


def box_cases(field, world):
    # NullableBoxPrimaryKeyRelatedField: "" means "no container"; everything else is a PrimaryKeyRelatedField.
    return (*relation_cases(field, world), _boundary("box:blank", "", expected=None))


def _json(reason, *pins, **hooks):
    return Domain(s.JSONField, reason, tuple(pins), **hooks)


def round2_registry():
    from apps.accounts.serializers_attestation import AttestationPayloadField
    from apps.admin_api.serializers_inventory_assets import NullableBoxPrimaryKeyRelatedField
    from apps.admin_api.serializers_loan_policy import LoanReminderOffsetsField
    from apps.admin_api.serializers_space_packs import PackConfigurationField
    from apps.bookings.serializers_loan_context import SafeInteger as BookingSafeInteger
    from apps.devices.serializers_integrations import ClampedNumber
    from apps.events.hackathons.admission_inputs import LiteralBoolean
    from apps.events.serializers_certificate_templates import CertificateParametersField
    from apps.events.serializers_loan_context import SafeInteger as EventSafeInteger
    from apps.events.serializers_website_state import EventEditorialSections
    from apps.forms_schema.serializers import CustomFormSchemaField, FormEditorDocumentField
    from apps.integrations.serializers_timing import MoneyTimingOptionsField
    from apps.makerspaces.public_page_contract import SectionsField
    from apps.makerspaces.public_stats_settings_serializers import _KeyListField
    from apps.payments.event_payouts.serializers import AwareDateTime

    safe = lambda module: (f"{module}:SafeInteger.to_internal_value", "2a4c95b715763191")  # noqa: E731
    return {
        BookingSafeInteger: Domain(None, "Integer in [minimum, 2**53-1]; any other type is refused.",
                                   (safe("apps.bookings.serializers_loan_context"),), extra=safe_integer_cases,
                                   finite=lambda field: True, seed=lambda field, world: field.minimum),
        EventSafeInteger: Domain(None, "Integer in [minimum, 2**53-1]; any other type is refused.",
                                 (safe("apps.events.serializers_loan_context"),), extra=safe_integer_cases,
                                 finite=lambda field: True, seed=lambda field, world: field.minimum),
        LiteralBoolean: Domain(
            s.BooleanField, "BooleanField that refuses every non-bool JSON type.",
            (("apps.events.hackathons.admission_inputs:LiteralBoolean.to_internal_value", "d1044d7fb303a113"),),
            extra=literal_boolean_cases, finite=lambda field: True),
        AwareDateTime: Domain(
            s.DateTimeField, "DateTimeField that refuses naive datetimes and text.",
            (("apps.payments.event_payouts.serializers:AwareDateTime.to_internal_value", "9c37a3d6d67b60aa"),),
            extra=aware_datetime_cases, finite=lambda field: True),
        ClampedNumber: Domain(
            None, "Finite number clamped into [low, high]; non-numbers and non-finite values are refused.",
            (("apps.devices.serializers_integrations:ClampedNumber.to_internal_value", "fb711cfa1206641d"),
             ("apps.devices.serializers_integrations:clamp", "9b9ef4fe66efd5e6")),
            extra=clamped_cases, finite=lambda field: True, seed=lambda field, world: field.low),
        CertificateParametersField: Domain(
            None, "v3 document passes through; v1/v2 layout is CertificateParametersSerializer's contract.",
            (("apps.events.serializers_certificate_templates:CertificateParametersField", "f4c5f8c03b530e19"),
             ("apps.events.certificate_templates:normalize_certificate_template", "c0698385bd4e7f16"),
             ("apps.events.certificate_templates:_studio_document", "f71b8cd8ecdc7083")),
            extra=certificate_parameters_cases, finite=lambda field: True),
        _KeyListField: Domain(
            s.ListField, "ListField of unique choices, max_length = limit.",
            (("apps.makerspaces.public_stats_settings_serializers:_KeyListField.__init__", "7462c530eb4c33a1"),
             ("apps.makerspaces.public_stats_settings_serializers:_KeyListField.to_internal_value", "39c074504c1c99a1")),
            sized=lambda field, size, world: _distinct(field, size), extra=key_list_cases),
        EventEditorialSections: Domain(
            s.ListField, "SectionsField subclass: ListField of Section, max 20.",
            (("apps.makerspaces.public_page_contract:SectionsField.__init__", "3bc433943c2ef068"),
             ("apps.events.serializers_website_state:EventEditorialSections", "9afb03c8c83f65ec"))),
        NullableBoxPrimaryKeyRelatedField: Domain(
            None, "PrimaryKeyRelatedField where the empty string means no container.",
            (("apps.admin_api.serializers_inventory_assets:NullableBoxPrimaryKeyRelatedField.to_internal_value",
              "ff2894a17d171afc"),), extra=box_cases, finite=lambda field: True),
        AttestationPayloadField: _json(
            "Pass-through JSON object; size bound is default_validators.",
            ("apps.accounts.serializers_attestation:AttestationPayloadField", "c036635084889ceb"),
            seed=lambda field, world: {"type": "development"}),
        LoanReminderOffsetsField: _json(
            "Pass-through JSON list; size bound is default_validators (service validates the hours).",
            ("apps.admin_api.serializers_loan_policy:LoanReminderOffsetsField", "d3b94e757226e973")),
        # 1290 sweep: pin the expanded policy schema and retained 100-item decoder bound; backend/apps/integrations/serializers_timing.py:8-25
        MoneyTimingOptionsField: _json(
            "JSON input capped at 100 items; validate_event_options checks allowed keys, offsets and digest values.",
            ("apps.integrations.serializers_timing:MoneyTimingOptionsField", "4d52c6f5be18dfff")),
        PackConfigurationField: _json(
            "Pass-through JSON object (signed pack); size bound is default_validators.",
            ("apps.admin_api.serializers_space_packs:PackConfigurationField", "f258783c06c33b25")),
        FormEditorDocumentField: _json(
            "Pass-through JSON command document; size bound is default_validators.",
            ("apps.forms_schema.serializers:FormEditorDocumentField", "0d678787b981bf95")),
        CustomFormSchemaField: _json(
            "JSON validated by validate_form_schema (forms_schema census); D01 owns only the size bound.",
            ("apps.forms_schema.serializers:CustomFormSchemaField.to_internal_value", "2ed97860eb86987e"),
            sized=lambda field, size, world: SKIP),
    }
