"""Resolver bridge into the ONE shared serializer-derived request factory.

D06 owns the sampler/world; D07 adds model/child bindings and complete bodies;
D10 owns runtime serializer selection. D09 joins every missing mounted input.
Unsupported protocols, ambiguous object identities and missing domain facts raise
named gaps. They never become exemptions, xfails or successful empty requests.
"""
import re
from dataclasses import dataclass
from types import SimpleNamespace

import pytest
from django.db import transaction
from django.urls import resolve

# 1290 sweep: capture the real evidence validators at collection, before the autouse conftest stubs replace them;
# d07_sweep_batch02_rows.return_evidence_io reads them lazily when a D09 run builds the return mounts.
from tests.census.adapters import d06_runtime  # noqa: F401
from tests.census.adapters.d09_schema import schema_view
from tests.census.adapters.d10_factory import PreparedRequest, input_serializer
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter, World

PARAMETER = re.compile(r"<(?:(\w+):)?(\w+)>")


@dataclass(frozen=True)
class FactoryOperation:
    """D07 replaces the mounted path while retaining the D09 census identity."""
    path: str
    method: str
    cls: object
    callback: object
    name: str
    bare_name: str
    key: str

    @property
    def view_key(self):
        return self.cls.__module__ + "." + self.cls.__qualname__


def seeded_world():
    from apps.boxes.models import Box
    from apps.inventory.models import Category, InventoryAsset

    world = World.seed()
    world.objects.update(makerspace=world.space, user=world.actor)
    world.objects["category"] = Category.objects.create(
        makerspace=world.space, name="D09 category", slug="d09-category")
    world.objects["box"] = Box.objects.create(makerspace=world.space, label="D09 box")
    world.objects["asset"] = InventoryAsset.objects.create(
        makerspace=world.space, product=world.objects["product"], asset_tag="D09 tool")
    from apps.makerspaces.public_profile_handles import claim_for_signup, has_handle
    if not has_handle(world.actor):
        # The writer locks the account inside its caller's creation transaction.
        # Commit this setup before dispatch; never wrap HTTP in fixture atomicity.
        with transaction.atomic():
            assert claim_for_signup(world.actor) is not None
    return world


def seeded_row_binding(operation, world, name):
    """Round 4: bind a nested keyed route kwarg to the ONE seeded row it can only address.

    Two code-derived rules, both requiring exactly one distinct seeded row (never an invented ID):
    the kwarg names a model (`review`/`review_id`/`review_pk` -> model_name `review`), or it is the
    view's own lookup kwarg and the view's queryset/serializer model has a seeded row. Returns
    (row, attribute) or (None, None); the caller keeps its named gap when nothing is derivable.
    """
    cls = getattr(operation.callback, "cls", None)
    wanted = name.removesuffix("_id").removesuffix("_pk").replace("_", "").lower()
    lookup = "pk"
    rows = [row for row in world.objects.values()
            if getattr(getattr(row, "_meta", None), "model_name", None) == wanted]
    if not rows and cls is not None:
        field = getattr(cls, "lookup_field", None) or "pk"
        if name == (getattr(cls, "lookup_url_kwarg", None) or field):
            model = getattr(getattr(cls, "queryset", None), "model", None) or getattr(
                getattr(getattr(cls, "serializer_class", None), "Meta", None), "model", None)
            rows = [row for row in world.objects.values() if model is not None and isinstance(row, model)]
            lookup = field
    distinct = {row.pk: row for row in rows}
    if len(distinct) != 1:
        return None, None
    return next(iter(distinct.values())), lookup


def mounted_path(operation, world, *, bindings=None):
    """Use live serializer Meta.model for pk, explicit named world rows otherwise.

    A converter is never filled with an unused ID. Unbound object routes remain
    fixture gaps instead of returning a misleading passing 404 before validation.
    """
    known = {"makerspace_id": world.space.pk, "makerspace_pk": world.space.pk,
             "makerspace_slug": world.space.slug, "space_slug": world.space.slug,
             **(bindings or {})}
    if any(name == "pk" and name not in known for _converter, name in PARAMETER.findall(operation.path)):
        view, _inspector = schema_view(operation, actor=world.actor, kwargs=known)
        schema = input_serializer(view, operation.callback, operation.method, operation.path, operation.name)
        cls = schema if isinstance(schema, type) else type(schema)
        model = getattr(getattr(cls, "Meta", None), "model", None)
        candidates = {row.pk for row in world.objects.values() if model is not None and isinstance(row, model)}
        if len(candidates) != 1:
            raise UnsupportedAdapter(f"{operation.key}: pk needs one seeded {model} or explicit binding")
        known["pk"] = candidates.pop()

    def substitute(match):
        _converter, name = match.groups()
        if name in known:
            return str(known[name])
        row = world.objects.get(name.removesuffix("_id"))
        if row is None:
            row, lookup = seeded_row_binding(operation, world, name)
            if row is None:
                raise UnsupportedAdapter(f"{operation.key}: missing path binding {name}")
            return str(getattr(row, lookup))
        return str(row.slug if match[1] == "slug" else row.pk)

    path = PARAMETER.sub(substitute, operation.path)
    if any(part in path for part in ("(?", "^", "$")):
        raise UnsupportedAdapter(f"{operation.key}: regex route needs an explicit protocol path")
    match = resolve(path)
    assert match.view_name == operation.name, (operation.key, path, match.view_name)
    assert match.func is operation.callback, (operation.key, "Resolved a different mounted callback")
    return path


def prepare_operation(operation, world, *, transport="browser", bindings=None, values=None):
    if transport not in {"browser", "native"}:
        raise UnsupportedAdapter(f"Unknown transport {transport}")
    # D07 extends the one D06 sampler with code-derived model/child bindings,
    # annotated bodyless inputs, files and full serializer/object validation.
    # Adapt the resolver record only; do not copy that generator into D09.
    from tests.census.adapters.d07_factory import prepare
    from tests.census.adapters.d09_construction import validated
    if operation.name in {"machine-material-detail", "machine-materials"}:
        from apps.machines.models import MachineType
        from apps.machines.models_materials import MachineMaterial
        from tests.census.adapters.d07_models import local_row

        # 1290 sweep: a material's default [] is not a valid fixture; backend/apps/machines/models_materials.py:7,18
        key = MachineMaterial._meta.label
        if key not in world.objects:
            material = MachineMaterial(makerspace=world.space, machine_type=local_row(MachineType, world),
                                       name="D09 retained material", colours=["Natural"])
            material.full_clean()
            material.save()
            world.objects[key] = material
    adapted = FactoryOperation(path=operation.path, method=operation.method,
        cls=getattr(operation.callback, "cls", None), callback=operation.callback,
        name=operation.name, bare_name=operation.name.rsplit(":", 1)[-1], key=operation.key)
    command = prepare(adapted, world, transport=transport, bindings=bindings, values=values,
                      constructor=validated)
    context = SimpleNamespace(space=world.space, actor=world.actor, objects=world.objects,
                              client=world.clients[transport])
    return PreparedRequest(context, operation.method, command.path, command.body, command.serializer)


def constructed(operation, world, transport, probe):
    from rest_framework.serializers import ListSerializer
    from tests.census.adapters.d09_mounts import mount_inputs

    # 1290 sweep: prepare live aggregate selectors and cross-field facts before the shared decoder;
    # backend/apps/events/services_write_boundary.py:127-134, backend/apps/payments/services.py:36-47
    with mount_inputs(operation, world) as (bindings, values):
        request = prepare_operation(operation, world, transport=transport, bindings=bindings, values=values)
        if request.serializer is not None:
            assert request.serializer.partial is False
            assert request.serializer.is_valid() is True
            assert request.serializer.errors == ([] if isinstance(request.serializer, ListSerializer) else {})
        outcome = {"path": request.url, "validated": True}
        if probe is not None:
            probe(operation, request)
            outcome["decoder_corpus_exercised"] = True
    return outcome


def missing_adapter_attempts(operations, world, *, probe=None, domains=None, isolated_programme=False):
    """Invoke the shared factory for EVERY missing key in BOTH clients.

    Construction is partial coverage only. Protocol/state/authority gaps and
    unexpected exceptions remain distinct exact-key failures. The input census
    uses a fresh tenant for event workflows that prepare credentials before locks.
    """
    from tests.census.adapters.d09_event_mounts import owns_event_mount
    from tests.census.adapters.d09_worlds import DomainWorlds, new_programme_world, programme_operation
    from tests.census.assertions_census_D07 import rollback_block
    from tests.census.generated_inventory_census_D09 import ordered

    missing, built = {}, {}
    operations = tuple(ordered(operations))
    assert len({operation.key for operation in operations}) == len(operations)
    worlds = domains if domains is not None else DomainWorlds(world)
    for operation in operations:
        outcomes = {}
        if operation.path.startswith("/control/"):
            # Session + CSRF + form adapter built from the control-admin census builders (round 2).
            from tests.census.adapters.d09_control import control_outcomes
            try:
                built[operation.key] = control_outcomes(operation)
            except (Exception, pytest.fail.Exception) as error:
                missing[operation.key] = {transport: {"error": type(error).__name__, "reason": str(error)}
                                          for transport in ("browser", "native")}
            continue
        from tests.census.adapters.d09_raw_body import is_raw_body, raw_body_outcomes
        if is_raw_body(operation):
            try:
                built[operation.key] = raw_body_outcomes(operation, world)
            except (Exception, pytest.fail.Exception) as error:
                missing[operation.key] = {transport: {"error": type(error).__name__, "reason": str(error)}
                                          for transport in ("browser", "native")}
            continue
        from tests.census.adapters import d09_bodies, d09_mfa_forms
        try:
            explicit = d09_bodies.explicit_input_outcomes(operation, world) if probe is not None else None
            if explicit is not None:
                built[operation.key] = explicit
                continue
            builder = (d09_mfa_forms.mfa_form_outcomes if d09_mfa_forms.is_mfa_form(operation)
                       else d09_bodies.binary_chunk_outcomes if d09_bodies.is_binary_chunk(operation)
                       else d09_bodies.json_body_outcomes if d09_bodies.is_json_body(operation) else None)
            if builder is not None:
                # These protocols run their own decoder instead of a DRF serializer.
                built[operation.key] = builder(operation)
                continue
        except (Exception, pytest.fail.Exception) as error:
            missing[operation.key] = {transport: {"error": type(error).__name__, "reason": str(error)}
                                      for transport in ("browser", "native")}
            continue
        # 1290 sweep: these writer-backed mounts need autocommit even in the HTTP census fallback;
        # backend/apps/events/services_write_boundary.py:127-134
        separate_programme = owns_event_mount(operation) or (isolated_programme and programme_operation(operation))
        selected = None
        for transport in ("browser", "native"):
            saved_objects = None
            try:
                if separate_programme:
                    # 1290 sweep: the real setup writers prepare credentials in autocommit;
                    # backend/apps/events/services_write_boundary.py:129, backend/apps/events/credentials/preparation.py:27
                    programme = new_programme_world(operation)
                    from tests.census.adapters.d02_construction_keys import construction_keys
                    with construction_keys(programme.space):
                        outcomes[transport] = constructed(operation, programme, transport, probe)
                else:
                    if selected is None:
                        selected = worlds.for_operation(operation)
                    saved_objects = dict(selected.objects)
                    # The builders make many separate application calls. The block around them belongs to the harness,
                    # so the lock recorder judges each call's own transaction, as if it had been committed.
                    with rollback_block():
                        outcomes[transport] = constructed(operation, selected, transport, probe)
                        transaction.set_rollback(True)
            except (Exception, pytest.fail.Exception) as error:
                outcomes[transport] = {"error": type(error).__name__, "reason": str(error)}
            finally:
                if saved_objects is not None:
                    selected.objects.clear()
                    selected.objects.update(saved_objects)
                    for row in {id(row): row for row in saved_objects.values()}.values():
                        row.refresh_from_db()
        assert set(outcomes) == {"browser", "native"}
        if any("error" in outcome for outcome in outcomes.values()):
            missing[operation.key] = outcomes
        else:
            built[operation.key] = outcomes
    assert set(missing).isdisjoint(built)
    return missing, built
