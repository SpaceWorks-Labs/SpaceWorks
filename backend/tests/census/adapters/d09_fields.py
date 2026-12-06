"""Reviewed field semantics; inherited wire decoders are discovered by identity.

JSON subclasses with unchanged JSONField.to_internal_value defer domain checking
to their parent serializer/service. This proves their decoder only, never HTTP.
Custom form/schema/number semantics below cite their implementing source class.
"""
from rest_framework import serializers as s


def owner(field):
    return type(field).__module__ + "." + type(field).__qualname__


SAFE_INTEGERS = {
    "apps.bookings.serializers_loan_context.SafeInteger",
    "apps.events.serializers_loan_context.SafeInteger",
    "apps.devices.serializers_integrations.ClampedNumber",
}
# 1290 sweep: wall-clock input is local and offset-free; backend/apps/notifications/serializers_notices.py:19
WALL_CLOCK = "apps.notifications.serializers_notices.WallClockField"
PLAIN_TEXT = {
    "rest_framework_simplejwt.serializers.PasswordField",
}
REJECTED_TEXT = {
    "apps.accounts.safe_next.NextPathField",
    "apps.accounts.serializers_social.SocialProviderKeyField",
    "apps.event_reimbursements.serializers_request.Currency",
    "apps.payments.event_payouts.serializers.Currency",
    "apps.events.serializers_website_content.HttpLinkField",
    "apps.makerspaces.public_page_sections.URL",
}


def plain_json(field):
    if type(field).__module__ == "rest_framework.fields" and type(field).__name__ == "_UnvalidatedField":
        return True
    return (isinstance(field, s.JSONField)
            and type(field).to_internal_value is s.JSONField.to_internal_value)


def custom_invalid(field):
    key = owner(field)
    if key == WALL_CLOCK:
        return ({"bad": True}, [], "text", 7, 1.25, True), "invalid"
    if key in SAFE_INTEGERS:
        return ({"bad": True}, [], "text", True), "invalid"
    if key == "apps.forms_schema.serializers.CustomFormSchemaField":
        # Legacy [] and null are decided acceptance, not incorrect wire types.
        return (7, "text", True), (("invalid", "invalid") if field.form_context is not None else "invalid")
    if key == "apps.events.serializers_certificate_templates.CertificateParametersField":
        return (7, "text", True), "invalid"
    if plain_json(field):
        if machine_document(field) is not None:
            return ({"bad": True}, 7, 1.25, True), "invalid"
        return (), None
    return None


def max_items_limit(field):
    """Effective MaxItemsValidator cap of a plain JSON field, or None.

    Only fields whose EVERY validator is MaxItemsValidator qualify; any other validator needs its own oracle.
    """
    from apps.core.input_bounds import MaxItemsValidator

    if not plain_json(field) or not field.validators:
        return None
    if not all(type(v) is MaxItemsValidator for v in field.validators):
        return None
    return min(v.limit_value for v in field.validators)


def max_items_oracle(field, value):
    """Expected outcome of `value` under the cap: True when it must be refused (code max_length).

    Mirrors the validator's documented semantics: dict keys, list items and string CHARACTERS are counted;
    any other JSON value has no size and passes.
    """
    limit = max_items_limit(field)
    size = len(value) if isinstance(value, (dict, list, str)) else 0
    return size > limit


def max_items_boundaries(field):
    """(accepted, refused) payloads derived from the configured limit N: N and N+1 keys/items/characters."""
    n = max_items_limit(field)
    build = (
        lambda size: {str(i): 0 for i in range(size)},
        lambda size: [0] * size,
        lambda size: "x" * size,
    )
    return [make(n) for make in build], [make(n + 1) for make in build]


def custom_text(field):
    """Exact rejection codes for the fixed TEXT_CORPUS, or None for base handling."""
    if owner(field) in SAFE_INTEGERS | REJECTED_TEXT | {WALL_CLOCK}:
        return ("invalid",)
    if owner(field) == "apps.forms_schema.serializers.CustomFormSchemaField":
        return (("invalid", "invalid") if field.form_context is not None else ("invalid",))
    if owner(field) == "apps.events.serializers_certificate_templates.CertificateParametersField":
        return ("invalid",)
    if plain_json(field) and field.validators:
        if max_items_limit(field) is not None:
            return None  # Proven per value by max_items_oracle in d09_probes.text.
        if machine_document(field) is None:
            raise AssertionError((owner(field), "Missing validated-JSON oracle", field.validators))
    return None


def machine_document(field):
    from apps.core.input_bounds import MaxItemsValidator
    from apps.machines.models_materials import validate_colours
    from apps.machines.public_detail_validation import validate_public_fields

    if not plain_json(field):
        return None
    validators = tuple(type(v) if type(v) is MaxItemsValidator else v for v in field.validators)
    # 1290 sweep: length and list checks both run in declaration order;
    # backend/apps/machines/views_materials.py:58, backend/apps/machines/models_materials.py:7,
    # backend/apps/machines/serializers_machines.py:169, backend/apps/machines/public_detail_validation.py:2
    if validators == (MaxItemsValidator, validate_colours):
        return 100, (["Natural"], [f"Colour {n}" for n in range(100)]), (
            [], ["Natural", "natural"], [" "], [1], ["x" * 101])
    if validators == (MaxItemsValidator, validate_public_fields):
        return 2, ([], ["training", "queue_eta"]), (["training", "training"], ["unknown"], [{}])
    # Preserve the standalone validator contract if used without the size cap.
    if validators == (validate_colours,):
        return None, (["Natural"],), ([], ["Natural", "natural"])
    if validators == (validate_public_fields,):
        return None, ([], ["training", "queue_eta"]), (["training", "training"], ["unknown"])
    return None


def numeric_text_code(field, value, default):
    # Strict Integer subclasses reject strings BEFORE IntegerField's length cap.
    # MoneyField wraps DecimalField's decoder, then trims the VALIDATED value.
    # Decision 576: preserve that source contract, including its length cap.
    from apps.payments.money_fields import MoneyField

    if isinstance(field, (s.IntegerField, s.FloatField, s.DecimalField)):
        base = next(kind for kind in (s.IntegerField, s.FloatField, s.DecimalField) if isinstance(field, kind))
        decoder = type(field).to_internal_value
        bounded = decoder is base.to_internal_value or decoder is MoneyField.to_internal_value
        if bounded and len(value) > field.MAX_STRING_LENGTH:
            return "max_string_length"
    return default
