"""D01 round 3 domain fixtures: Currency, payouts Boolean, HttpLinkField, ModuleKeyListField and the JSON/Dict
subclasses that carry their size bound in ``default_validators`` (OpeningHours, QuietHours, notice settings, ...).

Same contract as ``d01_domain_fields``: every audited decoder is pinned by source fingerprint.
"""
from rest_framework import serializers as s

from tests.census.adapters.d01_domain_fields import SKIP, Domain
from tests.census.adapters.d01_round2_fields import literal_boolean_cases


def _boundary(*args, **kwargs):
    from tests.census.boundaries_census_D01 import Boundary
    return Boundary(*args, **kwargs)


def currency_cases(field, world):
    # normalize_supported_currency: trimmed, ASCII, exactly 3 letters, upper-cased, must be a supported tender.
    return (_boundary("currency:USD", "USD", expected="USD"), _boundary("currency:lower", "usd", expected="USD"),
            _boundary("currency:padded", " eur ", expected="EUR"),
            _boundary("currency:unsupported", "XXX", "invalid"), _boundary("currency:short", "US", "invalid"),
            _boundary("currency:long", "USDD", "invalid"), _boundary("currency:digits", "U5D", "invalid"),
            _boundary("currency:non_ascii", "ÜSD", "invalid"))


def http_link_cases(field, world):
    return (_boundary("link:https", "https://a.co/x"), _boundary("link:http", "http://a.co/x"),
            _boundary("link:ftp", "ftp://a.co/x", "invalid"))


def _distinct_choices(field, size, world):
    keys = list(field.child.choices)
    return keys[:size] if size <= len(keys) else SKIP


def module_key_cases(field, world):
    first = next(iter(field.child.choices))
    # canonical_module_keys drops duplicate strings, keeping first-seen order.
    return (_boundary("modules:duplicate_collapsed", [first, first], expected=[first]),)


def opening_hours_sized(field, size, world=None):
    """{} at 0 keys, the weekly+exceptions document at 2, and the same document padded with extra keys above."""
    if size == 0:
        return {}
    if size < 2 or size == 1:
        return SKIP
    return {"weekly": {}, "exceptions": {}, **{f"k{index}": 0 for index in range(size - 2)}}


def _pass_through(base, reason, *pins, **hooks):
    return Domain(base, reason, tuple(pins), **hooks)


def round3_registry():
    from apps.admin_api.serializers_creation_setup import ModuleKeyListField
    from apps.event_reimbursements.serializers_request import Currency as ReimbursementCurrency
    from apps.events.serializers_website_content import HttpLinkField
    from apps.hardware_requests.replay_payload_serializers import ReplayPayloadField
    from apps.integrations.notification_event_preferences import (
        OperationalNoticeSettingsField, QuietHoursField, SummaryRecipientsField,
    )
    from apps.makerspaces.opening_hours_schema import OpeningHoursField
    from apps.operations.report_schedule_rules import ReportConditionField
    from apps.admin_api.serializers_notification_rules import StrictBooleanField
    from apps.operations.serializers_report_schedules import ReportScheduleFiltersField
    from apps.apiclients.views_oauth_apps import _RedirectUrisField
    from apps.payments.event_payouts.serializers import Boolean as PayoutBoolean, Currency as PayoutCurrency
    from apps.admin_api.serializers_theme import ThemeConfigField

    currency_pin = ("apps.payments.currencies:normalize_supported_currency", "2718c021ed7d0ccc")
    pe = "apps.integrations.notification_event_preferences"
    return {
        ReimbursementCurrency: Domain(
            None, "Supported 3-letter tender code, normalised to upper case by normalize_supported_currency.",
            (("apps.event_reimbursements.serializers_request:Currency.to_internal_value", "69f7bc66e7de980d"),
             currency_pin), extra=currency_cases, seed=lambda field, world: "USD", finite=lambda field: True),
        PayoutCurrency: Domain(
            None, "Supported 3-letter tender code, normalised to upper case by normalize_supported_currency.",
            (("apps.payments.event_payouts.serializers:Currency.to_internal_value", "af96e07cef9f4a68"),
             currency_pin), extra=currency_cases, seed=lambda field, world: "USD", finite=lambda field: True),
        PayoutBoolean: Domain(
            s.BooleanField, "BooleanField that refuses every non-bool JSON type.",
            (("apps.payments.event_payouts.serializers:Boolean.to_internal_value", "4cb325fb8aa9df2e"),),
            extra=literal_boolean_cases, finite=lambda field: True),
        ReportScheduleFiltersField: _pass_through(
            s.JSONField, "Pass-through JSON object; the typed filter schema is validated by the schedule serializer, the key count is bounded.",
            ("apps.operations.serializers_report_schedules:ReportScheduleFiltersField", "5895cc125a4c9ba4"), seed=lambda field, world: {}),
        StrictBooleanField: Domain(
            s.BooleanField, "BooleanField that refuses every non-bool JSON type.",
            (("apps.admin_api.serializers_notification_rules:StrictBooleanField.to_internal_value", "6589d1c35afc9bdd"),),
            extra=literal_boolean_cases, finite=lambda field: True),
        _RedirectUrisField: Domain(
            s.ListField, "ListField of redirect URI strings (max 20, non-empty); only the read side (get_attribute) is custom.",
            (("apps.apiclients.views_oauth_apps:_RedirectUrisField", "116bd1f0bc71f4e3"),)),
        HttpLinkField: Domain(
            s.URLField, "URLField(max_length=500, allow_blank) that additionally refuses every non-HTTP(S) scheme.",
            (("apps.events.serializers_website_content:HttpLinkField.__init__", "945f9dff707a4343"),
             ("apps.events.serializers_website_content:HttpLinkField.to_internal_value", "ee28608b457e39d6")),
            extra=http_link_cases),
        ModuleKeyListField: Domain(
            s.ListField, "ListField of module-key choices; retired keys are canonicalised and duplicates dropped first.",
            (("apps.admin_api.serializers_creation_setup:ModuleKeyListField.to_internal_value", "d0f5a333b3a89fe6"),
             ("apps.makerspaces.module_aliases:canonical_module_keys", "d9bb9538c9a2f498"),
             ("apps.makerspaces.module_aliases:canonical_module_key", "752a5e0c5d5bab7d")),
            sized=_distinct_choices, extra=module_key_cases),
        ThemeConfigField: _pass_through(
            s.JSONField, "Pass-through JSON object (mode/colours/logo); the key count is default_validators, the colour grammar and contrast are validate_theme_config.",
            ("apps.admin_api.serializers_theme:ThemeConfigField", "76d1e82f71cd1b98"), seed=lambda field, world: {}),
        OpeningHoursField: _pass_through(
            s.JSONField, "Pass-through JSON object ({} or weekly+exceptions); the key count is default_validators.",
            ("apps.makerspaces.opening_hours_schema:OpeningHoursField", "d57ae498a0754e47"),
            sized=opening_hours_sized, seed=lambda field, world: {}),
        QuietHoursField: _pass_through(
            s.JSONField, "Pass-through JSON object ({} or start/end/timezone); the key count is default_validators.",
            (f"{pe}:QuietHoursField", "94230acb6babd7f2")),
        OperationalNoticeSettingsField: _pass_through(
            s.JSONField, "Pass-through JSON object; the serializer validates the settings, the key count is bounded.",
            (f"{pe}:OperationalNoticeSettingsField", "e9b2f49147e74331")),
        SummaryRecipientsField: _pass_through(
            s.DictField, "DictField of space id -> bounded id list; the key count is default_validators.",
            (f"{pe}:SummaryRecipientsField", "63bd3a4b46f0c83b")),
        ReportConditionField: _pass_through(
            s.DictField, "DictField with a size-bounded JSON child; the typed condition is validated downstream.",
            ("apps.operations.report_schedule_rules:ReportConditionField", "4c5de2887564a6ad")),
        ReplayPayloadField: _pass_through(
            s.DictField, "DictField with a size-bounded JSON child; the domain payload is validated by its replay serializer.",
            ("apps.hardware_requests.replay_payload_serializers:ReplayPayloadField", "5d197fac9aa1b7d7")),
    }
