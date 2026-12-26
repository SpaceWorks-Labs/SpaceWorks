"""D01 round 8: serializer ``validate_<field>`` fixtures for text/identifier fields whose rule the generic samples miss.

Same contract as ``d01_method_fixtures`` (pinned by the audited method's source fingerprint, keyed by serializer
class and field name, inherited through the class MRO). Every entry lists values the rule must ACCEPT with their
independently written canonical form, values it must REFUSE, and (for a length-bounded field) the over-length
refusal, which DRF reports as ``max_length`` before the peer rule runs.
"""
from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

from tests.census.adapters.d01_domain_fields import SKIP
from tests.census.adapters.d01_function_validators import FunctionFixture

V4 = "6f1d2c3a-4b5e-4f60-8a71-92b3c4d5e6f7"


def _boundary(*args, **kwargs):
    from tests.census.boundaries_census_D01 import Boundary
    return Boundary(*args, **kwargs)


def _text(accept, refuse, *, blank=False):
    """accept = ((value, canonical), ...), refuse = (value, ...); an over-length case when the field is bounded."""
    def cases(field):
        found = [_boundary(f"accept:{value[:12]}", value, expected=canonical) for value, canonical in accept]
        found += [_boundary(f"refuse:{value[:12]}", value, "invalid") for value in refuse]
        if blank and getattr(field, "allow_blank", False):
            found.append(_boundary("accept:blank", "", expected=""))
        if getattr(field, "max_length", None):
            found.append(_boundary("refuse:over_length", "9" * (field.max_length + 1), "max_length"))
        return tuple(found)
    return cases


def _entry(ref, pin, seed, cases, sized=lambda field, size: SKIP, entry_key="entry"):
    return FunctionFixture(ref, pin, seed=lambda field: seed, sized=sized, cases=cases, inherent=False,
                           entry_key=entry_key)


def _generation_cases(field):
    nil, v1, upper = "00000000-0000-0000-0000-000000000000", "c232ab00-9414-11ec-b3c8-9f6bdeced846", V4.upper()
    return (_boundary("generation:v4", V4, expected=UUID(V4)),
            *(_boundary(f"generation:{label}", value, "invalid")
              for label, value in (("nil", nil), ("v1", v1), ("upper", upper), ("int", 7), ("junk", "x"))),
            _boundary("uuid:below", -1, "invalid"), _boundary("uuid:above", 2**128, "invalid"))


def _grouping_values_cases(field):
    return tuple(replace(case, whole=True) for case in (
        _boundary("grouping:empty", {}, expected={}),
        _boundary("grouping:assign_and_clear", {"01": 2, "3": None}, expected={1: 2, 3: None}),
        _boundary("grouping:max_dimensions", {str(i): 1 for i in range(1, 13)},
                  expected={i: 1 for i in range(1, 13)}),
        _boundary("grouping:too_many", {str(i): 1 for i in range(1, 14)}, "grouping_dimension_limit"),
        _boundary("grouping:duplicate", {"1": 2, "01": 3}, "invalid_dimension_id"),
        _boundary("grouping:zero", {"0": 1}, "invalid_dimension_id"),
        _boundary("grouping:non_ascii", {"١": 1}, "invalid_dimension_id"),
        _boundary("grouping:bigint_overflow", {str(2**63): 1}, "invalid_dimension_id"),
    ))


def _presence_cases(field):
    # JSON/Dict fields are decoded by the field alone (Boundary.field_only): the peer rule's refusals belong to the
    # service-level suites, so only accepted shapes are listed here.
    return (_boundary("presets:empty", []), _boundary("presets:bounds", [15, 480]))


def _presence_sized(field, size):
    return list(range(15, 15 + size)) if size <= 466 else SKIP


def _eligibility_sized(field, size):
    return {"required_tech_tags": ["x"]} if size == 1 else {} if size == 0 else SKIP


def _eligibility_cases(field):
    return (_boundary("rules:empty", {}), _boundary("rules:tags", {"required_tech_tags": ["x"]}))


STATE_KEYS = ("id", "q", "search", "ordering", "page", "status", "subject_type", "due_state", "archived", "low_stock",
              "role", "state", "starts_at", "ends_at", "action", "actor", "targetType", "targetId", "start", "end")


def _state_sized(field, size):
    return {key: "x" for key in STATE_KEYS[:size]} if size <= len(STATE_KEYS) else SKIP


def _state_cases(field):
    return (_boundary("state:one", {"q": "x"}),
            _boundary("state:over_keys", {**{key: "x" for key in STATE_KEYS}, "columns": "a"}, "max_length"))


def _window_start_cases(field):
    # WindowSerializer.validate re-emits ISO text and refuses end <= start on the END path, so the start field proves
    # its own endpoints only: the minimum is accepted, an out-of-calendar text is refused by the field itself.
    return (_boundary("start:min", datetime.min.replace(tzinfo=UTC), expected="0001-01-01T00:00:00+00:00"),
            _boundary("datetime:below", "0000-12-31T23:59:59Z", "invalid"),
            _boundary("datetime:above", "10000-01-01T00:00:00Z", "invalid"))


def _window_end_cases(field):
    return (_boundary("end:max", datetime.max.replace(tzinfo=UTC), expected="9999-12-31T23:59:59.999999+00:00"),
            _boundary("end:min_not_after_start", datetime.min.replace(tzinfo=UTC), "invalid"),
            _boundary("datetime:below", "0000-12-31T23:59:59Z", "invalid"),
            _boundary("datetime:above", "10000-01-01T00:00:00Z", "invalid"))


def _keyed_bool_fixture(keys, ref_fixture):
    """A DictField of booleans whose keys must be one of ``keys`` (visibility, report switches); field-only cases."""
    def sized(field, size):
        return {key: True for key in keys()[:size]} if size <= len(keys()) else SKIP

    def cases(field):
        full = {key: True for key in keys()}
        return (_boundary("keys:all_known", full), _boundary("keys:over", {**full, "census_extra": True}, "max_length"))
    return sized, cases


def _widget_keys():
    from apps.makerspaces.public_stats_catalogue import WIDGETS
    return list(WIDGETS)


def _switch_keys():
    from apps.events.report_switches import KEYS
    return list(KEYS)


def _periods():
    from apps.makerspaces.public_stats_settings import PERIODS
    return list(PERIODS)


def _vpa_sized(field, size):
    return "a" + "b" * (size - 6) + "@bank" if size >= 7 else SKIP


def _digits_sized(field, size):
    return "1" * size if 4 <= size <= 8 else SKIP


def _mime_cases(field):
    from django.conf import settings
    allowed = tuple(settings.EVIDENCE_ALLOWED_MIME)
    return (*(_boundary(f"mime:{value}", value, expected=value) for value in allowed),
            *(_boundary(f"mime:uppercase:{value}", value.upper(), expected=value) for value in allowed),
            _boundary("mime:unknown", "text/x-census", "invalid"),
            _boundary("mime:over_length", "x" * (field.max_length + 1), "max_length"))


def _mime(ref, pin):
    from django.conf import settings
    return _entry(ref, pin, sorted(settings.EVIDENCE_ALLOWED_MIME)[0], _mime_cases)


def build():
    from tests.census.adapters.d01_method_fixtures_r8_pins import PINS

    def pin(ref):
        return PINS[ref]

    result = {}
    groupings = "apps.groupings.serializers"
    ref = f"{groupings}:MemberGroupingsWriteSerializer.validate_values"
    result[(groupings, "MemberGroupingsWriteSerializer", "values")] = _entry(
        ref, pin(ref), {"1": 1}, _grouping_values_cases, entry_key="1")
    for module in ("apps.bookings.serializers_loan_context", "apps.events.serializers_loan_context"):
        ref = f"{module}:ContextCAS.validate_expected_generation"
        result[(module, "ContextCAS", "expected_generation")] = _entry(ref, pin(ref), V4, _generation_cases)
    ip, billing = "apps.accounts.views_platform_ip_access", "apps.payments.views_billing"
    plans, msg = "apps.admin_api.serializers_membership_plans", "apps.integrations.messaging.serializers"
    creds = "apps.integrations.serializers_platform_credentials"
    phone = ((("+14155552671", "+14155552671"),), ("x", "12345", "+0"))
    for key, ref, seed, cases, sized in (
        ((ip, "IPAccessRuleSerializer", "cidr"), f"{ip}:IPAccessRuleSerializer.validate_cidr", "203.0.113.7",
         _text((("203.0.113.7", "203.0.113.7/32"), ("203.0.113.0/24", "203.0.113.0/24"),
                ("203.0.113.5/24", "203.0.113.0/24"), ("2001:db8::/48", "2001:db8::/48")),
               ("x", "300.1.1.1", "203.0.113.0/33")), None),
        ((billing, "BillingSettingsSerializer", "upi_vpa"), f"{billing}:BillingSettingsSerializer.validate_upi_vpa",
         "ab@bank", _text((("ab@bank", "ab@bank"), ("name.x-y@okbank", "name.x-y@okbank")),
                          ("x", "ab@", "@bank", "a@b")), _vpa_sized),
        ((plans, "MembershipPlanSerializer", "sac_code"), f"{plans}:MembershipPlanSerializer.validate_sac_code", "1234",
         _text((("1234", "1234"), ("12345678", "12345678")), ("123", "abcd")), _digits_sized),
        ((msg, "MessagingSettingsSerializer", "sms_from_number"),
         f"{msg}:MessagingSettingsSerializer.validate_sms_from_number", "+14155552671", _text(*phone), None),
        ((creds, "SmsTestSerializer", "to"), f"{creds}:SmsTestSerializer.validate_to", "+14155552671",
         _text(*phone), None),
    ):
        result[key] = _entry(ref, pin(ref), seed, cases, *([sized] if sized else []))
    mix = "apps.admin_api.serializers_makerspace_validation"
    ref = f"{mix}:MakerspaceValidationMixin.validate_presence_preset_minutes"
    result[(mix, "MakerspaceValidationMixin", "presence_preset_minutes")] = _entry(
        ref, pin(ref), [15], _presence_cases, sized=_presence_sized)
    window = "apps.events.contributions.serializers"
    ref = f"{window}:WindowSerializer.validate"
    for name, seed, cases in (("starts_at", datetime(2030, 1, 1, tzinfo=UTC), _window_start_cases),
                              ("ends_at", datetime(2030, 1, 2, tzinfo=UTC), _window_end_cases)):
        result[(window, "WindowSerializer", name)] = _entry(ref, pin(ref), seed, cases)
    views = "apps.operations.serializers_saved_views"
    ref = f"{views}:SavedViewSerializer.validate_state"
    result[(views, "SavedViewSerializer", "state")] = _entry(ref, pin(ref), {"q": "x"}, _state_cases, sized=_state_sized, entry_key="q")
    for module, cls, name, keys in (
            ("apps.makerspaces.public_stats_settings_serializers", "PublicStatsSettingsSerializer", "visibility", _widget_keys),
            ("apps.events.views_event_surface_settings", "ReportSwitchesInput", "switches", _switch_keys)):
        ref = f"{module}:{cls}.validate_{name}"
        sized, cases = _keyed_bool_fixture(keys, ref)
        result[(module, cls, name)] = _entry(ref, pin(ref), {keys()[0]: True}, cases, sized=sized, entry_key=keys()[0])
    stats = "apps.makerspaces.public_stats_settings_serializers"
    ref = f"{stats}:PublicStatsSettingsSerializer.validate_period"
    result[(stats, "PublicStatsSettingsSerializer", "period")] = _entry(
        ref, pin(ref), "month", _text(tuple((key, key) for key in _periods()), ("x", "Month", "week")))
    hosting = "apps.managed_hosting.serializers"
    ref = f"{hosting}:HostingBillingSettingsSerializer.validate_provider"
    result[(hosting, "HostingBillingSettingsSerializer", "provider")] = _entry(
        ref, pin(ref), "stripe", _text((("stripe", "stripe"), ("razorpay", "razorpay")), ("x", "Stripe", "paypal"),
                                       blank=True))
    judging = "apps.events.judging.serializers"
    ref = f"{judging}:TrackInput.validate_eligibility_rules"
    result[(judging, "TrackInput", "eligibility_rules")] = _entry(
        ref, pin(ref), {"required_tech_tags": ["x"]}, _eligibility_cases, sized=_eligibility_sized,
        entry_key="required_tech_tags")
    for module, name in (("apps.evidence.serializers", "EvidenceUrlRequestSerializer"),
                         ("apps.hardware_requests.kiosk_serializers", "KioskEvidencePrepareSerializer")):
        ref = f"{module}:{name}.validate_content_type"
        result[(module, name, "content_type")] = _mime(ref, pin(ref))
    return result


class _Lazy(dict):
    """Built on first lookup: the fixtures read Django settings."""
    built = False

    def get(self, key, default=None):
        if not self.built:
            self.built = True
            self.update(build())
        return super().get(key, default)


R8_METHODS = _Lazy()
