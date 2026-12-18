"""Code-derived audit inputs; building a request alone never certifies coverage.

Reuse D06's sampler and D09/D10's resolver and runtime serializer discovery.
This layer preserves controller context and the real seeded update instance,
which DRF's uniqueness and object validators need. HTTP authority stays real.
"""
from types import SimpleNamespace

from django.urls import resolve
from rest_framework.exceptions import ValidationError

from tests.census.adapters.d09_factory import mounted_path, seeded_world
from tests.census.adapters.d09_schema import schema_view
from tests.census.adapters.d10_factory import PreparedRequest, input_serializer
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter, body_for
from tests.census.input_inventory_census_D09 import instantiate

# Exact protocol exceptions, never coverage exemptions. DRF's inherited destroy
# consumes no input serializer; it still requires a real scoped object and audits.
BODYLESS = {
    ("admin-category-detail", "DELETE"):
        "CategoryDetailView inherits DestroyModelMixin.destroy; no request body is consumed.",
}


def prepare_operation(operation, world, *, transport="browser", bindings=None, values=None):
    """Build and validate a full request before sending either audit probe.

    Missing objects, semantic values, schemas and protocols raise explicit harness
    gaps. They are never transformed into empty bodies, exemptions or xfails.
    Caller-owned exact status/action contracts are independent of generated input.
    """
    if transport not in {"browser", "native"} or transport not in world.clients:
        raise UnsupportedAdapter(f"Missing real {transport} client")
    path = mounted_path(operation, world, bindings=bindings)
    match = resolve(path)
    context_world = SimpleNamespace(space=world.space, actor=world.actor, objects=world.objects,
                                    client=world.clients[transport])
    if (operation.name, operation.method) in BODYLESS:
        if values:
            raise UnsupportedAdapter(f"{operation.key}: bodyless operation received input")
        return PreparedRequest(context_world, operation.method, path, {}, None)

    view, _inspector = schema_view(operation, actor=world.actor, kwargs=match.kwargs)
    view.swagger_fake_view = False
    schema = input_serializer(view, operation.callback, operation.method, path, operation.name)
    getter = getattr(view, "get_serializer_context", None)
    context = getter() if callable(getter) else {"request": view.request, "view": view, "format": None}
    instance = None
    if operation.method in {"PATCH", "PUT"}:
        serializer_cls = schema if isinstance(schema, type) else type(schema)
        model = getattr(getattr(serializer_cls, "Meta", None), "model", None)
        lookup = getattr(view, "lookup_field", "pk")
        lookup_kwarg = getattr(view, "lookup_url_kwarg", None) or lookup
        if model is not None and lookup_kwarg in match.kwargs:
            candidates = {row.pk: row for row in world.objects.values()
                          if isinstance(row, model) and str(getattr(row, lookup)) == str(match.kwargs[lookup_kwarg])
                          and getattr(row, "makerspace_id", world.space.pk) == world.space.pk}
            if len(candidates) != 1:
                raise UnsupportedAdapter(f"{operation.key}: update needs one seeded {model}")
            instance = next(iter(candidates.values()))
    serializer = instantiate(schema, instance=instance, context=context)
    body = body_for(serializer, world, overrides=values)
    checked = instantiate(schema, instance=instance, data=body, context=context, partial=False)
    try:
        checked.is_valid(raise_exception=True)
    except ValidationError as error:
        raise UnsupportedAdapter(f"{operation.key}: domain values required: {error.get_codes()}") from error
    return PreparedRequest(context_world, operation.method, path, body, checked)


__all__ = ["BODYLESS", "UnsupportedAdapter", "prepare_operation", "seeded_world"]
