"""D07 world/binding bridge into the shared D06/D09/D10 request factory.

Reuses the shared sampler, inspector and sender, adding local ORM child bindings
and complete validation. Missing semantic facts remain explicit adapter errors.
"""
from dataclasses import dataclass
import socket
from types import SimpleNamespace
from unittest.mock import patch

from tests.census.adapters.d09_factory import mounted_path
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter, World


def public_dns(_hostname, port, *_args, **_kwargs):
    """A deterministic public answer for factory validation, never a DNS query."""
    return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.216.34", port))]


@dataclass
class Command:
    operation: object
    client: object
    path: str
    body: object
    bindings: dict
    serializer: object = None
    input_kind: str = "read"
    query: dict = None  # round 14 lane D: required query facts of a GET (`d07_route_inputs_r14d.QUERY`)

    def send(self):
        from tests.census.inventory_census_D07 import send
        return send(self.client, self.operation, body=self.body, bindings=self.bindings, query=self.query)


def seeded_world():
    """Seed an enabled space, a real MFA actor, objects and both JWT transports."""
    from tests.census.adapters.d09_factory import seeded_world as seed

    return seed()


def from_objects(space, actor, objects, clients):
    rows = {str(key): row for key, row in objects.items()}
    rows.update(makerspace=space, user=actor)
    from tests.census.adapters.d07_workflow_rows import named_objects
    rows.update(named_objects(rows))
    return World(space=space, actor=actor, objects=rows, clients=clients)


def bindings_for(operation, world):
    """Use authoritative owner-model metadata, never an arbitrary numeric pk."""
    from django.apps import apps
    from apps.makerspaces.origin_scope_routes import MODEL_LOOKUPS
    from tests.census.adapters.d07_models import local_row
    from tests.census.inventory_census_D07 import PARAM

    lookup = MODEL_LOOKUPS.get(operation.bare_name)
    from apps.accounts.claim_routes_public_pages import MAKERSPACE_PAGE_EDITORS
    if operation.bare_name in MAKERSPACE_PAGE_EDITORS:
        # Public-page editor pk denotes Makerspace, per page_route_targets.
        return {"pk": world.space.pk}
    if lookup is None:
        # D02 uses the same authoritative programme target catalogue: pk is
        # Event/Series there, not a child chosen from an arbitrary integer.
        from tests.census.adapters.d02_dispatch import _owner_model
        owner = _owner_model(operation)
        if owner is not None:
            lookup = (owner,)
    if lookup is None:
        from rest_framework import generics
        from tests.census.adapters.d07_models import returned_model
        from tests.census.adapters.d07_source import mounted_view
        # DRF's retrieve/update/destroy mixins resolve the declared lookup on
        # get_queryset(); there need not be a literal pk= in the app handler.
        generic_objects = (generics.RetrieveAPIView, generics.UpdateAPIView, generics.DestroyAPIView,
                           generics.RetrieveUpdateAPIView, generics.RetrieveDestroyAPIView,
                           generics.RetrieveUpdateDestroyAPIView)
        if operation.cls and issubclass(operation.cls, generic_objects):
            cls = mounted_view(operation)
            model = returned_model(cls.get_queryset, {"self": cls, "cls": cls})
            name, attribute = cls.lookup_url_kwarg or cls.lookup_field, cls.lookup_field
            if model is not None and name in {part for _converter, part in PARAM.findall(operation.path)}:
                return {name: getattr(local_row(model, world), attribute)}
        return {}
    row = local_row(apps.get_model(lookup[0]), world)
    return {name: row.pk for _converter, name in PARAM.findall(operation.path)
            if name in {"pk", "product_pk"}}


def prepare(operation, world, *, transport="browser", values=None, bindings=None, constructor=None,
            seed_family=True, route_defaults=True):
    """Build a valid local request before a caller poisons exactly one selector.

    A read has no input serializer; commands use the actual input serializer,
    its request/view context, and full validation in D10's shared factory.
    An opt-in constructor may extend candidate generation; the default path is
    unchanged for D01/D02/D07/D10 and always retains complete validation.
    A caller with a complete aggregate can also skip the legacy route fact
    discovery and state builders while retaining URL and serializer validation.
    """
    from tests.census.adapters.d07_models import child_bindings, local_row

    if transport not in world.clients:
        raise UnsupportedAdapter(f"Missing {transport} transport")
    if getattr(operation.callback, "cls", None) is None:
        raise UnsupportedAdapter(f"{operation.key}: function/form protocol needs a reviewed adapter")
    # 1290 sweep: an explicitly seeded local aggregate already has its reviewed state; backend/apps/events/hackathons/views_review.py:62-81
    if seed_family:
        from tests.census.adapters.d07_workflow_rows import prepare_family
        prepare_family(operation, world)
    # 1290 sweep: keep explicit event fixtures independent of legacy fact discovery that creates a second round; backend/apps/events/judging/views_pairwise.py:39-61
    built = {}
    if route_defaults:
        from tests.census.adapters.d07_route_inputs_r13 import route_inputs
        from tests.census.adapters.d07_route_inputs_r14d import facts_for
        from tests.census.adapters.d07_route_inputs_r14c import facts_for as facts_for_c
        from tests.census.inv_lanes_D07 import facts_for as inventory_lane_facts
        from tests.census.adapters.d07_state_builders import prepare_state

        facts = {**route_inputs(operation, world), **facts_for(operation, world),
                 **facts_for_c(operation, world), **inventory_lane_facts(operation, world)}
        if facts:
            values = {**facts, **(values or {})}
        built = prepare_state(operation, world)
    # 1290 sweep: a caller-supplied request/job owner already identifies the subject; backend/apps/admin_api/views_member_request_files.py:34-40
    supplied = {**built, **(bindings or {})}
    defaults = {} if "pk" in supplied else bindings_for(operation, world)
    bound = child_bindings(operation, world, {**defaults, **supplied})
    path = mounted_path(operation, world, bindings=bound)
    from django.urls import resolve
    match = resolve(path)
    if operation.method == "GET":
        if not route_defaults:
            return Command(operation, world.clients[transport], path, {}, match.kwargs)
        from tests.census.adapters.d07_route_inputs_r14d import query_for
        from tests.census.adapters.d07_route_inputs_r14c import query_for as query_for_c
        return Command(operation, world.clients[transport], path, {}, match.kwargs, query=query_for(operation) or query_for_c(operation, world))
    from tests.census.adapters.d09_schema import schema_view
    from tests.census.adapters.d07_inputs import input_schema, validated

    # D09's bridge supplies a namespace, while D07 supplies a frozen dataclass.
    # The inspector needs this small protocol, not a particular record type.
    inspected = SimpleNamespace(callback=operation.callback, path=path,
                                method=operation.method, key=operation.key)
    view, inspector = schema_view(inspected, actor=world.actor, kwargs=match.kwargs)
    view.swagger_fake_view = False
    schema = input_schema(operation, view, inspector, path, world=world)  # 1290 sweep: resolve the cancellation decoder from the addressed fixture; backend/apps/events/views_broadcasts.py:79-92
    if schema is None:
        if values:
            raise UnsupportedAdapter(f"{operation.key}: declared bodyless command received input")
        return Command(operation, world.clients[transport], path, {}, match.kwargs, input_kind="no_input")
    kind = schema if isinstance(schema, type) else type(schema)
    model = getattr(getattr(kind, "Meta", None), "model", None)
    instance = None
    if operation.method in {"PATCH", "PUT"} and model is not None:
        rows = {row.pk: row for row in world.objects.values() if isinstance(row, model)}
        target = bound.get("pk", bound.get("product_pk"))
        instance = rows.get(target)
        if instance is None:
            instance = local_row(model, world)
    context = {"request": view.request, "view": view, "space": world.space, "makerspace": world.space, "format": None,
               "makerspace_id": world.space.pk}
    context.update({name: value for name, value in match.kwargs.items() if name not in context})  # URL kwargs a view passes on (round 14 lane C)
    options = {"context": context, "instance": instance, "partial": False}
    # URL/SSRF validators still run; input construction must never contact DNS.
    # Restore the census DNS refusal before the actual HTTP command is sent.
    with patch("socket.getaddrinfo", side_effect=public_dns):
        body, validator = (constructor or validated)(schema, world, options, values, operation)
    from rest_framework.serializers import ListSerializer
    has_fields = isinstance(validator, ListSerializer) or any(not field.read_only for field in validator.fields.values())
    kind = "fields" if has_fields else "no_input"
    if kind == "no_input":
        assert body == {} and validator.validated_data == {}, "Bodyless serializer gained input"
    return Command(operation, world.clients[transport], path, body, match.kwargs, validator, kind)


def related_request(operation, fixture, name, transport):
    """Validate a local relation control before replacing it by a foreign pk."""
    from tests.census.test_related_census_D07 import writable_relations

    actor = fixture.actors["space_manager"]
    rows = {"product": fixture.product, "asset": fixture.asset}
    rows.update({model._meta.label: row for model, row in fixture.local.items()})
    world = from_objects(fixture.home, actor, rows, fixture.clients["space_manager"])
    model = writable_relations(operation, actor)[name].get_queryset().model
    local = next(row for row in rows.values() if isinstance(row, model))
    return prepare(operation, world, transport=transport, values={name: local.pk})
