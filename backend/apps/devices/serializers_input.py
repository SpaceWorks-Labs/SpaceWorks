"""Run storage validation without consuming a report's other serializer errors."""
from contextvars import ContextVar

from django.core.validators import ProhibitNullCharactersValidator
from rest_framework import serializers
from rest_framework.exceptions import ErrorDetail
from rest_framework.settings import api_settings
from rest_framework.validators import ProhibitSurrogateCharactersValidator

from apps.devices.input_safety import JSON_TEXT_LIMIT, json_strings, storable_text

STORAGE_ERRORS = {
    "null_characters_not_allowed": ProhibitNullCharactersValidator.message,
    "surrogate_characters_not_allowed": ProhibitSurrogateCharactersValidator.message,
}
_native_validation = ContextVar("device_serializer_native_validation", default=False)


def _child(field, name):
    fields = getattr(field, "fields", None)
    return fields.get(name) if fields is not None else getattr(field, "child", None)


def _storage_details(serializer, data, *, declared_lengths=True):
    failures = {}
    for path, value in json_strings(data):
        field = serializer
        for name in path:
            field = _child(field, name)
        limit = JSON_TEXT_LIMIT
        if isinstance(field, serializers.CharField) and declared_lengths and field.max_length is not None:
            limit = field.max_length
            if field.trim_whitespace:
                value = value.strip()
        code = storable_text(value, limit)
        if code is None:
            continue
        message = (serializers.CharField.default_error_messages[code].format(max_length=limit)
                   if code == "max_length" else STORAGE_ERRORS[code])
        if code == "surrogate_characters_not_allowed":
            message = message.format(code_point=next(ord(char) for char in value if "\ud800" <= char <= "\udfff"))
        names = path if path and isinstance(path[0], str) else ()
        if names and names[-1] is None:  # An unsafe object key belongs to its parent.
            names = names[:-1]
        node = failures
        for name in names:
            node = node.setdefault(name, {})
        node.setdefault(None, []).append(ErrorDetail(message, code=code))
    return failures


def _safe_details(detail):
    if isinstance(detail, dict):
        return {("<field name>" if isinstance(key, str) and storable_text(key) else key): _safe_details(value)
                for key, value in detail.items()}
    if isinstance(detail, list):
        return [_safe_details(item) for item in detail]
    # ChoiceField can interpolate the raw input in its error message.
    message = detail.replace("\x00", "\\u0000").encode("utf-8", "backslashreplace").decode("utf-8")
    return ErrorDetail(message, code=detail.code)


def _merge_messages(native, storage):
    if isinstance(native, ErrorDetail):
        native = [native]
    codes = {error.code for error in native}
    return [*native, *(error for error in storage if error.code not in codes)]


def _storage_messages(storage):
    for name, detail in storage.items():
        if name is None:
            yield from detail
        else:
            yield from _storage_messages(detail)


def _merge_details(field, data, native, storage):
    if not storage:
        return native
    own = storage.get(None, ())
    children = {name: detail for name, detail in storage.items() if name is not None}
    non_field = api_settings.NON_FIELD_ERRORS_KEY
    if isinstance(field, serializers.ListSerializer) and isinstance(data, list):
        # DRF's positional list can contain both field errors and item-level message lists.
        if not native or (isinstance(native, list) and isinstance(native[0], (dict, list))):
            return [_merge_details(field.child, item, native[index] if native else {}, children.get(index, {}))
                    for index, item in enumerate(data)]
        if isinstance(native, dict):
            if non_field in native:
                return {**native, non_field: _merge_messages(native[non_field], _storage_messages(storage))}
            return {index: _merge_details(field.child, data[index], native.get(index, {}), children.get(index, {}))
                    for index in sorted(native.keys() | children.keys())}
    if native and isinstance(native, (ErrorDetail, list)):
        return _merge_messages(native, _storage_messages(storage))
    if not children and not isinstance(native, dict) and not isinstance(field, serializers.BaseSerializer):
        return _merge_messages(native, own)

    details = dict(native) if isinstance(native, dict) else {}
    for name, child in children.items():
        value = data.get(name) if isinstance(data, dict) else None
        details[name] = _merge_details(_child(field, name), value, details.get(name, []), child)
    if own:
        details[non_field] = _merge_messages(details.get(non_field, []), own)
    return details


class StorableSerializer(serializers.Serializer):
    def validate_storable(self, data):
        storage = _storage_details(self, data)
        if not storage:
            return
        native = _safe_details(self.validation_errors(data))
        # The serializer decides which declared lengths it reaches and reports.
        additional = _storage_details(self, data, declared_lengths=False) if native else storage
        raise serializers.ValidationError(_merge_details(self, data, native, additional))

    def validation_errors(self, data):
        """Run normal DRF validation, including nested fields, without the storage preflight."""
        token = _native_validation.set(True)
        try:
            self.run_validation(data)
        except serializers.ValidationError as exc:
            return exc.detail
        finally:
            _native_validation.reset(token)
        return {}

    def to_internal_value(self, data):
        if not _native_validation.get():
            self.validate_storable(data)
        self.check_field_names(data)
        return super().to_internal_value(data)

    def check_field_names(self, data):
        pass
