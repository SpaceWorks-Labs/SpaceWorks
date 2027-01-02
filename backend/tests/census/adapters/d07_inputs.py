"""D07 factory extensions: explicit bodyless contracts and fully validated samples."""
import inspect

from drf_spectacular.drainage import get_override
from rest_framework import serializers

from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter, _value


def input_schema(operation, view, inspector, path, *, world=None):
    if (getattr(operation, "bare_name", None), operation.method) == ("public-tool-return", "POST") and (
            world is not None and "d09_public_return_loan" in world.objects):
        from apps.hardware_requests.self_checkout_serializers import PublicToolScanSerializer

        # The factory sends a signed-in account in a member-accounts space and
        # omits the checklist query parameter, selecting the actual return.
        return PublicToolScanSerializer
    # 1290 sweep: only the addressed v1 fixture selects the empty queue or cancel decoder; backend/apps/events/views_broadcasts.py:79-93
    fixtures = {"admin-event-broadcast-cancel": "d07_cancel_campaign", "admin-event-broadcast-queue": "d07_queue_campaign"}
    if world is not None and operation.method == "POST" and getattr(operation, "bare_name", None) in fixtures:
        campaign = world.objects.get(fixtures[operation.bare_name])
        if campaign is not None and (campaign.pk, campaign.render_schema_version) == (view.kwargs["campaign_id"], 1):
            from apps.events.serializers_admin import EmptyActionSerializer
            return EmptyActionSerializer
    # 1290 sweep: validate the reviewed recommendation branch of the dispatch serializer; backend/apps/event_reimbursements/serializers_finance.py:88-114 and views_admin.py:79-88
    if (getattr(operation, "bare_name", None), operation.method) == ("admin-event-reimbursement-claim-review", "POST"):
        from apps.event_reimbursements.serializers_finance import ClaimRecommendationCommand
        return ClaimRecommendationCommand
    from tests.census.adapters.d02_variants import explicit
    if explicit(operation) is not None:  # a reviewed (view, mounted action) -> serializer choice (d02_variants.EXPLICIT)
        return explicit(operation)
    from tests.census.adapters.d10_factory import input_serializer
    from tests.census.adapters.d07_source import consumes_body
    from tests.census.input_inventory_census_D09 import schema_variants

    from tests.census.adapters.d07_source import configured_view

    action = getattr(operation.callback, "actions", {}).get(operation.method.lower(), operation.method.lower())
    handler = getattr(view, action)
    # Review R1 finding 4: branch pruning reads class constants, so every body
    # decision uses the MOUNTED class (as_view initkwargs), never type(view).
    initkwargs = getattr(operation.callback, "initkwargs", None) or {}
    try:
        mounted = configured_view(type(view), tuple(sorted(initkwargs.items())))
    except TypeError:
        raise UnsupportedAdapter(f"{operation.key}: unhashable as_view initkwargs need a reviewed adapter")
    annotation = get_override(handler, "schema") or getattr(handler, "kwargs", {}).get("schema")
    if annotation is not None:
        # Prefer the explicitly annotated REQUEST over conservative AST discovery
        # (which can also find serializers passed to response helper functions).
        declared = inspector.get_request_serializer()
        if isinstance(declared, dict) and "application/json" in declared:
            declared = declared["application/json"]  # Select the actual JSON transport branch.
        variants = schema_variants(declared)
        if len(variants) == 1:
            return variants[0]
        if len(variants) > 1:
            # A polymorphic annotation documents every branch; the mounted view's
            # class constants (as_view(action=...)) may leave exactly one reachable.
            from tests.census.adapters.d07_reachable import select_variant
            chosen = select_variant(variants, getattr(handler, "__func__", handler), mounted)
            if chosen is not None:
                return chosen
        method = annotation.__dict__.get("get_request_serializer")
        closure = inspect.getclosurevars(method).nonlocals if inspect.isfunction(method) else {}
        if "request" in closure and closure["request"] is None:
            if consumes_body(handler, mounted) and not strict_empty(operation, path, view):
                raise UnsupportedAdapter(f"{operation.key}: bodyless annotation now consumes input; review schema")
            return None  # extend_schema(request=None), not an undocumented body.
    # Decision 581: an absent request schema is an asserted input disposition.
    # Inspect the handler's app call graph as well: undocumented request.data or
    # helper-consumed bodies must not be mistaken for bodyless commands.
    if not schema_variants(inspector.get_request_serializer()) and not consumes_body(handler, mounted):
        return None
    return input_serializer(view, operation.callback, operation.method, path, operation.name)


def strict_empty(operation, path, view):
    """request=None plus a body read is bodyless only through fieldless strict decoders.

    Decision 581: D01's classification (handler constructors, request reads and
    the strict-empty decoder proof, assert_no_input) decides it; any field,
    raw read or unresolved forwarding keeps the input obligation.
    """
    from tests.census.adapters.d01_classification import assert_no_input, classify
    from tests.census.input_inventory_census_D09 import Operation

    probe = Operation(operation.path, operation.method, type(view).__module__ + "." + type(view).__qualname__,
                      operation.callback, operation.name)
    contract = classify(probe)
    if contract.kind != "no_input" or not contract.variants:
        return False
    assert_no_input(contract)
    return True


def sample(field, world, name):
    """Extend the existing sampler; do not bypass custom/object validators."""
    from django.core.validators import URLValidator
    urls = [validator for validator in field.validators if isinstance(validator, URLValidator)]
    if isinstance(field, serializers.URLField) or urls:
        value = "https://www.google.com/maps" if name == "map_url" else "https://example.com"
        field.run_validation(value)
        return value
    if isinstance(field, serializers.CharField) and not isinstance(field, serializers.ChoiceField):
        facts = {"currency": "usd", "original_currency": "usd", "timezone": "UTC", "country": "IN",
                 "period": "month", "grain": "day", "email": "census@example.test"}
        if name in facts:
            field.run_validation(facts[name])
            return facts[name]
    if isinstance(field, serializers.TimeField):
        return "12:00:00"
    if isinstance(field, serializers.CharField) and any(hasattr(item, "regex") for item in field.validators):
        # A syntactically valid value generated FROM the declared pattern; the
        # field's own validators still run. Semantic freshness (a preview digest
        # or revision) is a handler check after admission, never claimed here.
        from tests.census.adapters.d07_regex import matching
        return matching(field, name)
    if isinstance(field, serializers.FileField):
        from django.core.files.uploadedfile import SimpleUploadedFile
        # Real, decodable 1x1 PNG bytes, usable by ImageField and multipart parsers.
        import base64
        data = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII=")
        return SimpleUploadedFile("census.png", data, content_type="image/png")
    if isinstance(field, serializers.DictField):
        return {} if field.allow_empty else {"census": sample(field.child, world, name + ".census")}
    if isinstance(field, serializers.JSONField):
        return {}  # The complete field/object validator must accept this shape.
    if isinstance(field, serializers.ListSerializer):
        return [payload(field.child, world)]
    if isinstance(field, serializers.BaseSerializer):
        return payload(field, world)
    if isinstance(field, serializers.ListField):
        return [sample(field.child, world, name + "[]") for _ in range(max(field.min_length or 0, 1))]
    if isinstance(field, serializers.ManyRelatedField):
        return [sample(field.child_relation, world, name + "[]")]
    if isinstance(field, serializers.RelatedField):
        from tests.census.adapters.d07_models import local_row
        queryset = field.get_queryset()
        if queryset is not None:
            local_row(queryset.model, world)
    try:
        return _value(field, world, name)
    except UnsupportedAdapter:
        if not type(field).__module__.startswith("apps."):
            raise
        # Custom fields often wrap an ordinary input serializer (for example
        # CertificateParametersField). Derive that constructor from its code;
        # the custom field AND parent object validators still run below.
        from tests.census.adapters.serializer_factory_D06 import request_serializer
        wrapped = request_serializer(type(field).to_internal_value)
        return payload(wrapped(context=field.context), world)


def payload(serializer, world, values=None, *, optional=False):
    if isinstance(serializer, serializers.ListSerializer):
        if values is not None:
            return values
        return [payload(serializer.child, world, optional=optional)]
    from tests.census.adapters.d07_semantics import input_values
    values = {**input_values(serializer, world), **dict(values or {})}
    if values.keys() - serializer.fields.keys():
        raise UnsupportedAdapter(f"Unknown input fields: {sorted(values.keys() - serializer.fields.keys())}")
    for name, field in serializer.fields.items():
        if field.read_only:
            if name in values:
                raise UnsupportedAdapter(f"{name}: read-only input")
            continue
        if name in values:
            continue
        if field.required or (optional and isinstance(field, serializers.CharField)
                              and not isinstance(field, serializers.ChoiceField)):
            try:
                values[name] = sample(field, world, name)
            except serializers.SkipField as exc:
                if field.required:
                    raise UnsupportedAdapter(f"{name}: required input has no sample") from exc
    return values


def validated(schema, world, options, values, operation):
    from rest_framework.exceptions import ValidationError

    # One deterministic retry supplies optional text for "note OR answers"
    # validators. It never changes the validator, partial mode or supplied facts.
    last = None
    for optional in (False, True):
        body = payload(instantiate_input(schema, **options), world, values, optional=optional)
        validator = instantiate_input(schema, data=body, **options)
        try:
            validator.is_valid(raise_exception=True)
        except ValidationError as exc:
            last = exc
            continue
        return body, validator
    chosen = one_optional(schema, world, options, values, last)
    if chosen is not None:
        return chosen
    raise UnsupportedAdapter(f"{operation.key}: domain facts needed: {last.get_codes()}") from last


def one_optional(schema, world, options, values, error):
    """A cross-field rule: "exactly one of A or B", "give member_id or house".

    Two shapes only. (1) Every error is a non-field error of one (possibly
    nested) object: add ONE declared optional writable field of that object at a
    time. (2) Every error is keyed to a writable field the body omitted: add
    exactly those fields, one at a time. Declaration order; the first body the
    complete serializer accepts wins. Errors on supplied values are never
    searched around.
    """
    codes = error.get_codes()
    probe = instantiate_input(schema, **options)
    base = payload(probe, world, values)
    paths = non_field_paths(codes)
    if paths is None:
        if isinstance(probe, serializers.ListSerializer) or not isinstance(codes, dict):
            return None
        absent = [name for name in codes if name in probe.fields and name not in base
                  and not probe.fields[name].read_only]
        if not absent or len(absent) != len(codes):
            return None
        return _first_valid(schema, world, options, base, (), probe, absent)
    if len(paths) != 1:
        return None
    path = paths.pop()
    node, container = walk_path(probe, base, path)
    if not isinstance(node, serializers.Serializer) or not isinstance(container, dict):
        return None
    names = [name for name, field in node.fields.items() if not field.read_only and name not in container]
    return _first_valid(schema, world, options, base, path, node, names)


def walk_path(probe, base, path):
    """(object serializer, its body dict) at an error path, else (None, None).

    Review R1 finding 6: an int part indexes a list container and is valid only
    directly under a many=True serializer or a ListField of objects; a string
    part selects a declared field of an object serializer.
    """
    def listed(field):
        if isinstance(field, serializers.ListSerializer):
            return field.child
        if isinstance(field, serializers.ListField) and isinstance(field.child, serializers.Serializer):
            return field.child
        return None

    node, container, items = probe, base, listed(probe)
    try:
        for part in path:
            if isinstance(part, int):
                if items is None or not isinstance(container, list):
                    return None, None
                node, container, items = items, container[part], None
                continue
            if items is not None or not isinstance(node, serializers.Serializer):
                return None, None
            field = node.fields[part]
            node, container, items = field, container[part], listed(field)
    except (KeyError, IndexError, TypeError):
        return None, None
    if items is not None:
        return None, None
    return node, container


def _first_valid(schema, world, options, base, path, node, names):
    import copy

    for name in names:
        try:
            value = sample(node.fields[name], world, name)
        except (UnsupportedAdapter, serializers.SkipField):
            continue
        candidate = copy.deepcopy(base)
        target = candidate
        for part in path:
            target = target[part]
        target[name] = value
        validator = instantiate_input(schema, data=candidate, **options)
        if validator.is_valid():
            return candidate, validator
    return None


def non_field_paths(codes, path=()):
    """Paths of objects whose only errors are non-field; None if any field error."""
    from rest_framework.settings import api_settings

    if isinstance(codes, list) and codes and all(isinstance(item, dict) for item in codes):
        codes = {index: item for index, item in enumerate(codes) if item}  # ListSerializer errors
    if not isinstance(codes, dict):
        return None
    found = set()
    for name, value in codes.items():
        if name == api_settings.NON_FIELD_ERRORS_KEY:
            found.add(path)
            continue
        nested = non_field_paths(value, (*path, name))
        if nested is None:
            return None
        found |= nested
    return found


def instantiate_input(schema, **options):
    if isinstance(schema, type):
        return schema(**options)
    import copy
    result = copy.deepcopy(schema)
    for cache in ("_validated_data", "_errors", "_data"):
        result.__dict__.pop(cache, None)
    for name, value in options.items():
        # DRF exposes data/context as properties, not writable attributes.
        setattr(result, {"data": "initial_data", "context": "_context"}.get(name, name), value)
    return result
