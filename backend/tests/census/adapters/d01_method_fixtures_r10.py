"""D01 round 10: serializer ``validate_<field>`` fixtures for URL / origin / scope fields (same contract as r8).

Keyed by (module, serializer class, field), inherited through the MRO, pinned by the audited method's source
fingerprint. The generic ``x * n`` sample is not an https URL or a registered scope, so a length/size probe
tripped the peer rule instead of the bound; these entries supply a grammar-valid value of the exact length.
"""
from tests.census.adapters.d01_domain_fields import SKIP, fingerprint
from tests.census.adapters.d01_function_validators import FunctionFixture


def _boundary(*args, **kwargs):
    from tests.census.boundaries_census_D01 import Boundary
    return Boundary(*args, **kwargs)


def _entry(ref, pin, seed, cases, sized):
    return FunctionFixture(ref, pin, seed=lambda field: seed, sized=sized, cases=cases, inherent=False)


def _join_sized(field, size):
    prefix = "https://a.co/"
    return prefix + "x" * (size - len(prefix)) if size >= len(prefix) else SKIP


def _join_cases(field):
    return (_boundary("join:https", "https://a.co/x", expected="https://a.co/x"),
            _boundary("join:blank", "", expected=""),
            *(_boundary(f"join:{label}", value, "invalid") for label, value in (
                ("http", "http://a.co/x"), ("userinfo", "https://u:p@a.co/"), ("bare", "x"), ("space", "https://a.co/a b"))),
            _boundary("join:over_length", "https://a.co/" + "x" * field.max_length, "max_length"))


def _origins_sized(field, size):
    return [f"https://h{index}.example" for index in range(size)] if size <= 20 else SKIP


def _embed_cases(field):
    one = "https://a.example"
    return (_boundary("origins:one", [one], expected=[one]),
            _boundary("origins:port", ["https://a.example:8443"], expected=["https://a.example:8443"]),
            _boundary("origins:duplicate_collapses", [one, one], expected=[one]),
            *(_boundary(f"origins:{label}", [value], "invalid") for label, value in (
                ("http", "http://a.example"), ("path", "https://a.example/p"), ("upper", "https://A.example"),
                ("default_port", "https://a.example:443"))))


def _exact_cases(field):
    one = "https://a.example"
    return (_boundary("origins:one", [one], expected=[one]),
            _boundary("origins:http_allowed", ["http://a.example"], expected=["http://a.example"]),
            _boundary("origins:duplicate_collapses", [one, one], expected=[one]),
            *(_boundary(f"origins:{label}", [value], "invalid") for label, value in (
                ("ftp", "ftp://a.example"), ("path", "https://a.example/p"), ("blank_host", "https://"))))


def _scopes():
    # Scopes whose grant needs no companion scope; privileged-only ones are excluded (a tenant actor may grant these).
    from apps.apiclients.scope_grants import TENANT_GRANTABLE_SCOPES
    from apps.apiclients.scope_registry_booking_reads import ARRIVAL_READ
    needing = {ARRIVAL_READ, "participants:read", "participants:attendance:read"}
    return sorted(value for value in TENANT_GRANTABLE_SCOPES if value not in needing)


def _scopes_sized(field, size):
    available = _scopes()
    return available[:size] if size <= len(available) else SKIP


def _scopes_cases(field):
    one = _scopes()[0]
    return (_boundary("scopes:one", [one], expected=[one]),
            _boundary("scopes:duplicate", [one, one], "invalid"),
            _boundary("scopes:unknown", ["census:unknown"], "invalid"))


ANCHORS = {str(score): "x" for score in range(1, 6)}


def _anchor_sized(field, size):
    return dict(list(ANCHORS.items())[:size]) if size == 5 else SKIP


def _anchor_cases(field):
    return (_boundary("anchors:all_scores", dict(ANCHORS)),
            _boundary("anchors:over_keys", {**ANCHORS, "6": "x"}, "max_length"),
            _boundary("anchors:missing_score", {"1": "x"}, "invalid"))


def _origin_child_sized(field, size):
    """One origin of exactly ``size`` characters: ``https://`` plus a lowercase host (no path, port or userinfo)."""
    return "https://" + "a" * (size - len("https://")) if size > len("https://") else SKIP


def _no_cases(field):
    return ()


def _scope_child_cases(field):
    # No registered scope name is as long as the ceiling, so the at-limit value is SKIPPED (see _scope_child_sized);
    # the ceiling itself is still enforced exactly, before the vocabulary check runs.
    return (_boundary("scope:over_length", "x" * (field.max_length + 1), "max_length"),)


def _honeypot_cases(field):
    # A honeypot: any non-blank value is a bot signature and is refused, whatever its length; the column cap still
    # runs first (max_length), so only a value within it reaches the rule.
    return (_boundary("honeypot:blank", "", expected=""),
            _boundary("honeypot:filled", "x", "invalid"),
            _boundary("honeypot:max", "x" * field.max_length, "invalid"),
            _boundary("honeypot:over_length", "x" * (field.max_length + 1), "max_length"))


def _over_cases(label, value, code="max_length"):
    return lambda field: (_boundary(label, value(field) if callable(value) else value, code),)


def _checksum_cases(field):
    # open_pack seals the content; only the exact digest of the sibling fields is accepted (the complete valid body of
    # the adapter carries it), so every other text - at either length bound or beyond - is the typed mismatch.
    assert fingerprint("apps.makerspaces.space_pack_format:open_pack") == "ac246b2b011e148b", "pack integrity check changed"
    return tuple(_boundary(f"checksum:{label}", value, "invalid") for label, value in (
        ("at_min", "x" * field.min_length), ("hex_at_min", "0" * field.min_length), ("short", "x" * (field.min_length - 1)),
        ("long", "x" * (field.max_length + 1))))


def _no_sized(field, size):
    return SKIP


def build():
    pins = {
        "online": "1d99e380ad5054ab", "embed": "e07359ac70674b9d", "website": "825f3e3c34b0a084",
        "client_origins": "909ef727f52e0c21", "scopes": "16dbaf9c6fdbefea",
    }
    surface = "apps.events.serializers_public_surface"
    embed = "apps.events.views_event_surface_settings"
    website = "apps.makerspaces.website_settings_views"
    api = "apps.admin_api.api_client_serializers_clients"
    from tests.census.adapters.d01_method_fixtures import _not_in_future_datetime, _now
    sheet = "apps.payments.serializers_collection_sheet"
    judging = "apps.events.judging.serializers"
    templates = "apps.integrations.notification_api_serializers"
    return {
        (judging, "CriterionInput", "anchors"): FunctionFixture(
            f"{judging}:CriterionInput.validate_anchors", "fec9c95ff8002cb7", seed=lambda field: dict(ANCHORS), sized=_anchor_sized,
            cases=_anchor_cases, inherent=False, entry_key="1"),
        (sheet, "CollectionRowSerializer", "received_at"): FunctionFixture(
            f"{sheet}:CollectionRowSerializer.validate_received_at", "2ac4101c9e1f7d0c", seed=_now, sized=lambda field, size: SKIP,
            cases=_not_in_future_datetime, inherent=False),
        (surface, "EventPublicSurfaceInput", "join_url"): _entry(
            f"{surface}:EventPublicSurfaceInput.validate_join_url", pins["online"], "https://a.co/x", _join_cases, _join_sized),
        (embed, "EmbedPolicySerializer", "allowed_origins"): _entry(
            f"{embed}:EmbedPolicySerializer.validate_allowed_origins", pins["embed"], ["https://a.example"],
            _embed_cases, _origins_sized),
        (website, "WebsiteOriginsSerializer", "origins"): _entry(
            f"{website}:WebsiteOriginsSerializer.validate_origins", pins["website"], ["https://a.example"],
            _embed_cases, _origins_sized),
        (api, "ApiClientSerializer", "allowed_origins"): _entry(
            f"{api}:ApiClientSerializer.validate_allowed_origins", pins["client_origins"], ["https://a.example"],
            _exact_cases, _origins_sized),
        (api, "ApiKeyRequestSerializer", "allowed_origins"): _entry(
            f"{api}:ApiKeyRequestSerializer.validate_allowed_origins", pins["client_origins"], ["https://a.example"],
            _exact_cases, _origins_sized),
        ("apps.makerspaces.serializers_memberships", "MembershipRequestCreateSerializer", "website"): FunctionFixture(
            "apps.makerspaces.serializers_memberships:MembershipRequestCreateSerializer.validate_website", "44ef9bd1967d6824",
            seed=lambda field: "", sized=lambda field, size: SKIP, cases=_honeypot_cases, inherent=False),
        (embed, "EmbedPolicySerializer", "allowed_origins[]"): _entry(
            f"{embed}:EmbedPolicySerializer.validate_allowed_origins", pins["embed"], "https://a.example",
            _no_cases, _origin_child_sized),
        (website, "WebsiteOriginsSerializer", "origins[]"): _entry(
            f"{website}:WebsiteOriginsSerializer.validate_origins", pins["website"], "https://a.example",
            _no_cases, _origin_child_sized),
        (api, "ApiClientSerializer", "allowed_origins[]"): _entry(
            f"{api}:ApiClientSerializer.validate_allowed_origins", pins["client_origins"], "https://a.example",
            _no_cases, _origin_child_sized),
        (api, "ApiKeyRequestSerializer", "allowed_origins[]"): _entry(
            f"{api}:ApiKeyRequestSerializer.validate_allowed_origins", pins["client_origins"], "https://a.example",
            _no_cases, _origin_child_sized),
        ("apps.admin_api.serializers_space_packs", "SpacePackSerializer", "checksum"): FunctionFixture(
            "apps.admin_api.serializers_space_packs:SpacePackSerializer.to_internal_value", "04ec0002b9939e95",
            seed=lambda field: "0" * 64, sized=_no_sized, cases=_checksum_cases, inherent=False),
        (templates, "TemplateSerializer", "event"): _entry(
            f"{templates}:TemplateSerializer.validate", "bb8c9e805da20227", "notification_test",
            _over_cases("event:over_length", lambda field: "x" * (field.max_length + 1)), _no_sized),
        (templates, "TemplateSerializer", "variables"): _entry(
            f"{templates}:TemplateSerializer.validate", "bb8c9e805da20227", [],
            _over_cases("variables:over_length", lambda field: [f"v{index}" for index in range(field.max_length + 1)]),
            _no_sized),
        (templates, "TemplateSerializer", "variables[]"): _entry(
            f"{templates}:TemplateSerializer.validate", "bb8c9e805da20227", "document_kind",
            _over_cases("variable:over_length", lambda field: "x" * (field.max_length + 1)), _no_sized),
        (api, "ApiClientSerializer", "scopes[]"): _entry(
            f"{api}:ApiClientSerializer.validate_scopes", pins["scopes"], _scopes()[0],
            _scope_child_cases, lambda field, size: SKIP),
        (api, "ApiClientSerializer", "scopes"): _entry(
            f"{api}:ApiClientSerializer.validate_scopes", pins["scopes"], _scopes()[:1],
            _scopes_cases, _scopes_sized),
    }


class _Lazy(dict):
    built = False

    def get(self, key, default=None):
        if not self.built:
            self.built = True
            self.update(build())
        return super().get(key, default)


R10_METHODS = _Lazy()
