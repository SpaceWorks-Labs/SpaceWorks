"""Propagate URL selectors through real helper arguments before seeding objects.

D07 owns ORM construction. This adapter adds argument provenance: a view's `pk`
may become `event_id` in a service, while `assignment_id` selects a different row.
Ambiguous models and opaque protocol tokens remain explicit fixture gaps.
"""
from functools import lru_cache

from tests.census.adapters.d07_models import local_row
from tests.census.adapters.d09_factory import PARAMETER
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter


@lru_cache(maxsize=None)
def selector_models(cls, method, selector):
    """Reuse D07's kwargs, alias, super() and model-argument provenance.

    Round 4 copied only the simpler positional bridge. Keeping that fork here
    meant D07 improvements never reached D02's team/asset/assignment selectors.
    """
    from tests.census.adapters.d07_models import selector_models as discover
    return discover(getattr(cls, method), selector, cls)


def bindings_for(operation, world, owner_model=None):
    from django.apps import apps

    cls = getattr(operation.callback, "cls", None)
    if cls is None:
        raise UnsupportedAdapter(f"{operation.key}: non-DRF protocol requires an exact HTTP oracle")
    method = getattr(operation.callback, "actions", {}).get(operation.method.lower(), operation.method.lower())
    bound = {"makerspace_id": world.space.pk, "makerspace_pk": world.space.pk,
             "makerspace_slug": world.space.slug, "space_slug": world.space.slug}
    for converter, name in PARAMETER.findall(operation.path):
        if name in bound:
            continue
        from tests.census.adapters.d02_selector_proofs import proven_binding
        proven = proven_binding(operation, name, world)
        if proven is not None:
            bound[name] = proven
            continue
        if name == "pk" and owner_model:
            models = {apps.get_model(owner_model)}
        else:
            models = selector_models(cls, method, name)
        named = world.objects.get(name.removesuffix("_id"))
        if named is not None and models and type(named) in models:
            row = named
        elif len(models) != 1:
            if not models:
                from tests.census.adapters.d07_models import derived_binding
                value, _detail = derived_binding(getattr(cls, method), name, cls, converter, world)
                if value is not None:
                    bound[name] = value
                    continue
            # Existing named world rows are explicit domain fixtures, never IDs
            # guessed from a converter or borrowed from an unrelated table.
            row = world.objects.get(name.removesuffix("_id"))
            if row is None or models and type(row) not in models:
                raise UnsupportedAdapter(f"{operation.key}: {name} needs one proven model ({len(models)} found)")
        else:
            row = local_row(next(iter(models)), world)
        # A converter never determines which field was selected. Non-PK fields
        # (public_token, generation, form_key) use the shared lookup provenance.
        from tests.census.adapters.d07_selectors import selector_fields
        fields = selector_fields(getattr(cls, method), name, cls)
        attributes = {attribute for model, attribute in fields if isinstance(row, model)}
        if len(attributes) == 1:
            bound[name] = getattr(row, attributes.pop())
        elif fields or converter in {"slug", "uuid"} and not (name == "pk" or name.endswith("_id")):
            raise UnsupportedAdapter(f"{operation.key}: {name} needs one proven selector field")
        else:
            bound[name] = row.pk
    return bound
