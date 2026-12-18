"""Raw v2 metadata at HTTP boundaries; canonical snapshots stay server-owned."""
from rest_framework import serializers
from apps.core.input_bounds import MaxItemsValidator

V2_FORM_FIELDS = ("answers", "form", "derivations", "save_choices", "saved_detail_versions")
FORM_FIELDS = (*V2_FORM_FIELDS, "operation_id", "event_date_revision")


class RegistrationFormInput(serializers.Serializer):
    custom_answers = serializers.JSONField(required=False, allow_null=True, write_only=True, validators=[MaxItemsValidator(200)])
    answers = serializers.JSONField(required=False, allow_null=True, write_only=True, validators=[MaxItemsValidator(200)])
    form = serializers.JSONField(required=False, write_only=True, validators=[MaxItemsValidator(100)])
    operation_id = serializers.UUIDField(required=False, write_only=True)
    derivations = serializers.JSONField(required=False, write_only=True, validators=[MaxItemsValidator(200)])
    save_choices = serializers.JSONField(required=False, write_only=True, validators=[MaxItemsValidator(200)])
    saved_detail_versions = serializers.JSONField(required=False, write_only=True, validators=[MaxItemsValidator(200)])
    event_date_revision = serializers.IntegerField(required=False, min_value=1, write_only=True)

    def validate(self, attrs):
        schema = self.context.get("event").custom_form if self.context.get("event") else None
        operation = attrs.get("operation_id")
        keyed_create = getattr(self, "retain_create_intent", False) and operation is not None
        if keyed_create:
            intent = {key: attrs[key] for key in FORM_FIELDS if key in attrs and key != "operation_id"}
            if "custom_answers" in attrs:
                intent["answers"] = attrs["custom_answers"]
        result = normalize_form_attrs(attrs, schema=schema, defer_legacy_validation=keyed_create)
        if keyed_create:
            result["registration_form_intent"] = intent
        if getattr(self, "retain_operation_id", False) and operation is not None:
            result["operation_id"] = operation
        return result


def normalize_form_attrs(attrs, *, schema, defer_legacy_validation=False):
    if "answers" in attrs and "custom_answers" in attrs:
        raise serializers.ValidationError({"code": "answer_field_conflict"})
    v2 = isinstance(schema, dict) and schema.get("schema_version") == 2
    has_v2_input = any(key in attrs for key in V2_FORM_FIELDS)
    if not v2 and not (defer_legacy_validation and has_v2_input):
        if has_v2_input:
            raise serializers.ValidationError({"code": "invalid_form_input"})
        attrs.pop("operation_id", None)
        attrs.pop("event_date_revision", None)
        return attrs
    # For keyed creates, the service checks a receipt before rejecting v2 fields
    # against a legacy form. This also permits a retry after a form downgrade.
    attrs["form_payload"] = {key: attrs.pop(key) for key in FORM_FIELDS if key in attrs}
    if "custom_answers" in attrs:
        attrs["form_payload"]["answers"] = attrs.pop("custom_answers")
    return attrs
