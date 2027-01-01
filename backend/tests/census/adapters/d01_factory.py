"""D01 boundary mutations over the one shared serializer-derived input factory.

D06 owns field sampling/world authentication, D09 owns mounted object paths, D10
owns serializer selection. This extension supplies runtime context, update
instances and complete peer bodies for D01; it never guesses a domain success.
"""
from copy import deepcopy
from dataclasses import dataclass

from django.urls import resolve
from rest_framework import serializers as s
from rest_framework.exceptions import APIException
from rest_framework.test import APIRequestFactory

from tests.census.adapters.d09_factory import mounted_path, seeded_world as shared_world
from tests.census.adapters.d01_schema import input_serializer, schema_view
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
from tests.census.adapters.d07_inputs import payload, validated
from tests.census.boundaries_census_D01 import boundaries
from tests.census.input_inventory_census_D09 import instantiate
from tests.census.inventory_census_D01 import writable_fields


def seeded_world():
    from apps.makerspaces.public_profile_handles import claim_for_signup, has_handle

    world = shared_world()
    # Real bearer writes require the person's chosen handle (decision 308).
    # Complete the fixture through its service rather than bypassing that gate.
    if not has_handle(world.actor):
        # The writer's tenant-write admission would retain a shared source-gate xact lock on the
        # caller's connection (the module fixture's atomic block) and the census HTTP guard
        # rejects dispatch under one; admit on the dedicated boundary connection, as local_row does.
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        with boundary_tenant_write(world.space.pk):
            assert claim_for_signup(world.actor) is not None
    seed_relations(world)
    return world


def seed_relations(world):
    """Rows that D01 relation inputs (``machine_type``, ``default_plan``) point at; the shared world does not seed them.

    Each is a plain tenant-owned row created through its model, in the world's own makerspace, so the relation
    field's queryset (scoped to that makerspace) finds it exactly as a real client's picker would.
    """
    from apps.machines.models_catalog import MachineType
    from apps.makerspaces.models_membership_plans import MembershipPlan

    if not any(isinstance(row, MachineType) for row in world.objects.values()):
        world.objects["machine_type"] = MachineType.objects.create(
            makerspace=world.space, slug="d01-machine-type", name="D01 machine type")
    if not any(isinstance(row, MembershipPlan) for row in world.objects.values()):
        world.objects["membership_plan"] = MembershipPlan.objects.create(
            makerspace=world.space, name="D01 plan", interval=MembershipPlan.Interval.MONTHLY)
    seed_sponsorship_and_stock(world)
    seed_container_and_archives(world)


def seed_sponsorship_and_stock(world):
    """``organization``, ``tier`` and ``product_id``: each picker is scoped to the space, so each row belongs to it.

    An organisation has no space column; the sponsor picker admits it through its link to the space.
    """
    from apps.inventory.models import InventoryProduct
    from apps.organizations.models import Organization, OrganizationMakerspace
    from apps.payments.donations.models_sponsors import SponsorTier

    def absent(model):
        return not any(isinstance(row, model) for row in world.objects.values())

    if absent(Organization):
        organization = Organization.objects.create(slug="d01-organization", name="D01 organisation")
        OrganizationMakerspace.objects.create(
            organization=organization, makerspace=world.space,
            relationship=OrganizationMakerspace.Relationship.AFFILIATE)
        world.objects["organization"] = organization
    if absent(InventoryProduct):
        world.objects["inventory_product"] = InventoryProduct.objects.create(
            makerspace=world.space, name="D01 stock item", total_quantity=5, available_quantity=5)
    if absent(SponsorTier):
        world.objects["sponsor_tier"] = SponsorTier.objects.create(makerspace=world.space, name="D01 tier")


def seed_container_and_archives(world):
    """A container (``container`` relation) and one available restore point per scope (``archive`` relations).

    The shared relation resolver only offers rows stamped with the world's makerspace, so the deployment-scope archive
    carries it too: the decode under test is the serializer queryset (scope + status), not the row's tenancy.
    """
    from datetime import timedelta
    from uuid import uuid4

    from django.utils import timezone

    from apps.backup.models import BackupArchive
    from apps.boxes.models import Box

    if not any(isinstance(row, Box) for row in world.objects.values()):
        world.objects["container"] = Box.objects.create(makerspace=world.space, label="D01 container")
    existing = getattr(world, "d01_archives", None)
    if existing and BackupArchive.objects.filter(pk__in=[row.pk for row in existing.values()]).count() == len(existing):
        return
    expires = timezone.now() + timedelta(days=30)
    archives = {}
    for scope in (BackupArchive.Scope.DEPLOYMENT, BackupArchive.Scope.MAKERSPACE):
        archive_id = uuid4()
        archives[scope] = BackupArchive.objects.create(
            id=archive_id, scope=scope, makerspace=world.space, status=BackupArchive.Status.AVAILABLE,
            object_key=f"backup-archives/{scope}/{archive_id}.tar.age", expires_at=expires,
            completed_at=timezone.now())
    world.d01_archives = archives  # one at a time in world.objects: the seeding resolver refuses two rows of a model


def select_archive(operation, world):
    """Offer the restore point of the scope this operation's serializer queryset admits (space restore vs deployment)."""
    archives = getattr(world, "d01_archives", None)
    if not archives:
        return
    from apps.backup.models import BackupArchive
    for row in archives.values():
        for key in [key for key, value in world.objects.items() if value is row]:
            del world.objects[key]
    space_scope = "/makerspace/<int:makerspace_id>/restores" in operation.path
    world.objects["archive"] = archives[BackupArchive.Scope.MAKERSPACE if space_scope else BackupArchive.Scope.DEPLOYMENT]


def overlay(body, path, value):
    """Retain unrelated required peers, including siblings inside nested lists."""
    if not path:
        return deepcopy(value)
    part, *rest = path
    if isinstance(part, int):
        result = deepcopy(body) if isinstance(body, list) else []
        while len(result) <= part:
            result.append(None)
    else:
        result = deepcopy(body) if isinstance(body, dict) else {}
    previous = result[part] if isinstance(result, list) else result.get(part)
    result[part] = overlay(previous, rest, value)
    return result


# Their views hand the space to the serializer by hand (no get_serializer_context); without it the picker is empty.
_SPACE_ID_CONTEXT = {"LinkMachineConsumableSerializer", "SponsorSerializer", "PerkSerializer"}


def view_context(cls, context, world):
    if cls.__name__ in _SPACE_ID_CONTEXT:
        context["makerspace_id"] = world.space.pk
    return context


def complete_body(serializer, world, values=None):
    """Reuse the shared file/dict/custom-wrapper sampler added by D07."""
    if isinstance(serializer, s.ListSerializer) and values is None:
        return [payload(serializer.child, world) for _ in range(max(1, serializer.min_length or 0))]
    return payload(serializer, world, values)


@dataclass
class BoundaryAdapter:
    operation: object
    world: object
    transport: str
    url: str
    schema: object
    context: dict
    body: object
    instance: object = None

    def validate(self, body):
        validator = instantiate(self.schema, data=deepcopy(body), instance=self.instance,
                                context=self.context, partial=False)
        validator.is_valid(raise_exception=True)
        return validator

    def mutations(self):
        root = instantiate(self.schema, instance=self.instance, context=self.context)
        for path, field in writable_fields(root):
            for case in boundaries(field, world=self.world):
                if case.field_only:
                    continue  # field-level size cases (generic JSON/Dict samples) are decoder-layer only
                yield path, case, overlay(self.body, path, case.value)

    def send(self, body=None):
        """Real browser/device HTTP; callers own exact status/rows/audit oracles."""
        client = self.world.clients[self.transport]
        return getattr(client, self.operation.method.lower())(
            self.url, deepcopy(self.body if body is None else body), format="json")


def prepare(operation, world, *, transport="browser", bindings=None, values=None):
    """Require a full valid body before a boundary can be attributed to a field.

    Missing state/proof/file protocols remain named adapter gaps. Serializer
    acceptance alone never enrolls an operation as a complete HTTP proof.
    """
    if transport not in {"browser", "native"} or transport not in world.clients:
        raise UnsupportedAdapter(f"{operation.key}: missing {transport} client")
    if not hasattr(operation.callback, "cls"):
        raise UnsupportedAdapter(f"{operation.key}: Django form/raw protocol needs a dedicated adapter")
    # Resolve model-backed pk mounts with the same method-correct inspector as
    # the serializer factory, before delegating the remaining path bindings.
    bindings = dict(bindings or {})
    if "<int:pk>" in operation.path and "pk" not in bindings:
        probe, _inspector = schema_view(operation, actor=world.actor)
        schema = input_serializer(probe, operation.callback, operation.method,
                                  operation.path, operation.name)
        cls = schema if isinstance(schema, type) else type(schema)
        model = getattr(getattr(cls, "Meta", None), "model", None)
        candidates = {row.pk for row in world.objects.values()
                      if model is not None and isinstance(row, model)}
        if len(candidates) == 1:
            bindings["pk"] = candidates.pop()
    if "<" in operation.path or any(token in operation.path for token in ("(?", "^", "$")):
        if world.space is None:
            raise UnsupportedAdapter(f"{operation.key}: path requires a seeded tenant/object")
        url = mounted_path(operation, world, bindings=bindings)
    else:
        url = operation.path
    match = resolve(url)
    assert match.func is operation.callback and match.view_name == operation.name
    view, _inspector = schema_view(operation, kwargs=match.kwargs)
    view.swagger_fake_view = False
    raw = APIRequestFactory().generic(operation.method, url, **getattr(
        world.clients[transport], "_credentials", {}))
    raw.resolver_match = match
    view.request = view.initialize_request(raw)
    if world.actor is not None and view.request.user.pk != world.actor.pk:
        raise UnsupportedAdapter(f"{operation.key}: transport did not authenticate the seeded actor")
    schema = input_serializer(view, operation.callback, operation.method, url, operation.name)
    context = (view.get_serializer_context() if hasattr(view, "get_serializer_context")
               else {"request": view.request, "view": view, "format": None})
    instance = None
    cls = schema if isinstance(schema, type) else type(schema)
    view_context(cls, context, world)
    model = getattr(getattr(cls, "Meta", None), "model", None)
    if cls.__name__ == "TypedNameSerializer":
        context.setdefault("makerspace", world.space)  # the view hands over the space whose name is typed
    if cls.__name__ == "CommunityPolicySerializer":
        from apps.makerspaces.community_policy import policy_for
        instance = policy_for(world.space)  # one row per space, addressed by the space and not by its own key
    elif model is not None and operation.method in {"PATCH", "PUT"}:
        lookup = getattr(view, "lookup_url_kwarg", None) or getattr(view, "lookup_field", "pk")
        pk = match.kwargs.get(lookup)
        candidates = [row for row in world.objects.values()
                      if isinstance(row, model) and str(row.pk) == str(pk)]
        if len(candidates) != 1:
            raise UnsupportedAdapter(f"{operation.key}: seed one update instance for {lookup}={pk}")
        instance = candidates[0]
    try:
        options = {"instance": instance, "context": context, "partial": False}
        if isinstance(schema, s.ListSerializer) and values is None:
            values = complete_body(instantiate(schema, **options), world)
        body, _validator = validated(schema, world, options, values, operation)
    except APIException as error:
        # Some typed APIExceptions intentionally retain raw code/detail strings;
        # APIException.get_codes() assumes ErrorDetail leaves and would itself
        # raise AttributeError, concealing the actual missing domain fact.
        raise UnsupportedAdapter(
            f"{operation.key}: complete domain values required: {error.detail!r}") from error
    return BoundaryAdapter(operation, world, transport, url, schema, context, body, instance)
