"""Serializer-context peers when HTTP preparation lacks a path/domain fixture.

This object cannot send HTTP and never counts as a complete input/HTTP adapter.
It reuses D07's extension of D06's sampler; failures stay named fixture gaps.
"""
from dataclasses import dataclass

from tests.census.adapters.d07_inputs import UnsupportedAdapter, payload, validated
from tests.census.adapters.d01_schema import schema_view
from tests.census.adapters.d01_factory import complete_body, view_context
from tests.census.input_inventory_census_D09 import instantiate
from rest_framework import serializers


@dataclass
class DecoderInput:
    schema: object
    body: object
    context: dict
    instance: object = None
    world: object = None
    cross_field_validated: bool = True


def prepare_decoder(operation, variant, world):
    kwargs = {"makerspace_id": world.space.pk, "makerspace_slug": world.space.slug}
    view, _inspector = schema_view(operation, actor=world.actor, kwargs=kwargs)
    context = {"request": view.request, "view": view, "space": world.space,
               "makerspace": world.space, "format": None}
    if hasattr(view, "get_serializer_context"):
        context.update(view.get_serializer_context())
    kind = variant if isinstance(variant, type) else type(variant)
    view_context(kind, context, world)
    model = getattr(getattr(kind, "Meta", None), "model", None)
    rows = {row.pk: row for row in world.objects.values() if model and isinstance(row, model)}
    instance = next(iter(rows.values())) if len(rows) == 1 and operation.method in {"PUT", "PATCH"} else None
    options = {"context": context, "instance": instance, "partial": False}
    root = instantiate(variant, **options)
    values = complete_body(root, world) if isinstance(root, serializers.ListSerializer) else None
    try:
        body, _validator = validated(variant, world, options, values, operation)
        return DecoderInput(variant, body, context, instance, world)
    except UnsupportedAdapter:
        # validate() peer rules ("custom machine types need metering_unit", "received_at not in the future", a
        # provider/cidr/sac_code pairing...) need a per-serializer domain seed. The decoder layer exercises
        # field-level validation only (``to_internal_value`` never calls ``validate()``), so the required
        # fields sampled through the same D07 sampler are the complete peers for a boundary/omission probe. The
        # body stays flagged as not cross-field validated and still never counts as an HTTP adapter.
        body = seeded_payload(instantiate(variant, **options), world, values)
        return DecoderInput(variant, body, context, instance, world, cross_field_validated=False)


def seeded_payload(serializer, world, values=None):
    """D07's payload, but a custom field its sampler cannot derive uses the D01 domain-fixture seed.

    Only reached by the decoder-only fallback; the seed comes from the same audited, fingerprint-pinned domain
    entry that supplies the field's own boundary cases (``boundaries_census_D01.seed``), never a free guess.
    """
    from tests.census.adapters.d07_inputs import sample
    from tests.census.adapters.d01_domain_fields import domain_for
    from tests.census.boundaries_census_D01 import seed
    from tests.census.adapters.d01_function_validators import function_fixture
    if isinstance(serializer, serializers.ListSerializer):
        from tests.census.adapters.d01_serializer_seeds import serializer_seed
        return values if values is not None else [serializer_seed(serializer.child) or seeded_payload(serializer.child, world)]
    from tests.census.adapters.d07_semantics import input_values
    body = {**input_values(serializer, world), **dict(values or {})}
    for name, field in serializer.fields.items():
        if field.read_only or name in body or not field.required:
            continue
        if isinstance(field, serializers.ListSerializer):
            body[name] = [seeded_payload(field.child, world)]
        elif isinstance(field, serializers.Serializer):
            from tests.census.adapters.d01_serializer_seeds import serializer_seed
            body[name] = serializer_seed(field) or seeded_payload(field, world)
        elif (domain := domain_for(field)) is not None and domain.seed is not None:
            body[name] = domain.seed(field, world)
        elif (fixture := function_fixture(field)) is not None:
            body[name] = fixture.seed(field)  # the serializer's own validate_<field> rule has an audited seed
        else:
            try:
                body[name] = sample(field, world, name)
            except UnsupportedAdapter:
                body[name] = seed(field, world)
    return body
