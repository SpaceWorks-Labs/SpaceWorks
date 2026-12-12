"""D02 bridge to shared child bindings, bodyless metadata and complete inputs."""
from dataclasses import dataclass
from types import SimpleNamespace
from uuid import UUID

from django.urls import resolve
from rest_framework_simplejwt.tokens import AccessToken

from tests.census.adapters.d02_replay import keyed_request
from tests.census.adapters.d07_factory import prepare as shared_prepare
from tests.census.adapters.d07_inputs import input_schema
from tests.census.adapters.d09_factory import mounted_path
from tests.census.adapters.d09_schema import schema_view
from tests.census.adapters.d10_factory import PreparedRequest
from tests.census.input_inventory_census_D09 import Operation, instantiate


@dataclass(frozen=True)
class FactoryOperation(Operation):
    @property
    def cls(self):
        return getattr(self.callback, "cls", None)

    @property
    def bare_name(self):
        return self.name.rsplit(":", 1)[-1]


def input_contract(operation, actor=None, kwargs=None):
    """Use shared schema/body-consumption classification (decision 581).

    D07 also proves no request reads in the reachable app helpers for an absent
    schema. Missing metadata alone, signed bodies and ambiguous variants remain
    gaps. A ListSerializer is input even when it has no .fields attribute.
    """
    view, inspector = schema_view(operation, actor=actor, kwargs=kwargs)
    schema = input_schema(operation, view, inspector, operation.path)
    if schema is None:
        return "bodyless", None, inspector
    from tests.census.adapters.d02_variants import variant
    schema = variant(schema)
    serializer = instantiate(schema, context={"view": view, "request": view.request})
    fields = getattr(serializer, "fields", None)
    kind = "input" if fields is None or any(not field.read_only for field in fields.values()) else "bodyless"
    return kind, schema, inspector


def refresh_world(world):
    """Setup writers bump versions in the DB; the world holds the rows it built earlier.

    An expected_version read off a held row is stale by then (the 44 stale_version 409s).
    """
    from django.core.exceptions import ObjectDoesNotExist
    for row in world.objects.values():
        if hasattr(row, "_meta") and getattr(row, "pk", None) is not None:
            try:
                row.refresh_from_db()
            except (ObjectDoesNotExist, ValueError):
                pass


def prepare(operation, world, transport, bindings):
    refresh_world(world)
    adapted = FactoryOperation(operation.path, operation.method, operation.view_key,
                               operation.callback, operation.name)
    # shared_prepare seeds the family again (D07 prepare_family) AFTER the body facts below are read, and those
    # writers bump versions: seed first, so an expected_version/fingerprint is read off the final state (round 8).
    if adapted.view_key.startswith("apps.events.mentoring."):  # only where the seed's version bumps were proven stale
        from tests.census.adapters.d07_workflow_rows import prepare_family
        prepare_family(adapted, world)
        refresh_world(world)
    path = mounted_path(operation, world, bindings=bindings)
    match = resolve(path)
    kind, schema, inspector = input_contract(operation, world.actor, match.kwargs)
    values = {}
    if schema is not None:
        serializer = instantiate(schema, context={"view": inspector.view, "request": inspector.view.request})
        from tests.census.adapters.d02_creation import creation_values
        values.update(creation_values(operation, serializer, world, bindings))
        fields = getattr(serializer, "fields", {})
        if "expected_version" in fields:
            values.update(version_input(operation, world, bindings, serializer))
        from tests.census.adapters.d02_domain_inputs import values_for
        values.update(values_for(operation, serializer, world, bindings))
    from tests.census.adapters.d02_variants import constructor
    command = shared_prepare(adapted, world, transport=transport, bindings=bindings, values=values,
                             constructor=constructor)
    context = SimpleNamespace(space=world.space, actor=world.actor, objects=world.objects,
                              client=world.clients[transport], native_grant=None)
    if transport == "native" and operation.path.startswith("/api/v1/member/") and "<int:makerspace_id>" not in operation.path:
        # An account-level route has no makerspace target: a native client does not send X-Makerspace-Id for it,
        # and the selection is refused (origin_scope: 'Makerspace target could not be resolved') when it does.
        client = world.clients["native"]
        client.credentials(**{key: value for key, value in client._credentials.items() if key != "HTTP_X_MAKERSPACE_ID"})
    if transport == "native":
        token = AccessToken(context.client._credentials["HTTP_AUTHORIZATION"].removeprefix("Bearer "))
        context.native_grant = UUID(str(token["device_grant_id"]))
    prepared = PreparedRequest(context, operation.method, command.path, command.body, command.serializer)
    request = keyed_request(prepared, inspector=inspector)
    from tests.census.adapters.d02_telemetry import for_request
    request.telemetry = for_request(world, command.path, context.native_grant, operation.method,
                                    selected="HTTP_X_MAKERSPACE_ID" in getattr(context.client, "_credentials", {}))
    request.input_kind = kind
    return request


def version_input(operation, world, bindings, serializer):
    from tests.census.adapters.d02_family_hooks import version_override
    claimed = version_override(operation, world)
    if claimed is not None:
        return {"expected_version": claimed}
    from tests.census.adapters.d02_domain_inputs import values_for
    domain = values_for(operation, serializer, world, bindings)
    if "expected_version" in domain:
        return {"expected_version": domain["expected_version"]}
    # Library versions belong to a template, not the space/event. Creation's
    # zero is explicit at certificates/library.py::save (expected_version != 0).
    from apps.events.certificates.library_views import LibraryWriteSerializer
    if isinstance(serializer, LibraryWriteSerializer):
        template_id = bindings.get("template_id")
        if template_id is None:
            return {"expected_version": 0}
        from apps.events.certificates.library_models import EventCertificateLibraryTemplate
        template = EventCertificateLibraryTemplate.objects.get(pk=template_id, makerspace=world.space)
        return {"expected_version": template.version}
    # Team submission commands address the team in the URL but version the team's HackathonSubmission
    # (submissions/workflow.py::command compares project.version), never the HackathonTeam.
    cls = getattr(operation.callback, "cls", None)
    project = world.objects.get("submission")
    if (operation.view_key.startswith("apps.events.submissions.") and project is not None
            and getattr(cls, "__module__", "").endswith(".views_projects")
            and bindings.get("team_id") == project.team_id):
        project.refresh_from_db()
        return {"expected_version": project.version}
    from tests.census.adapters.d02_versions import bound_aggregate
    version = bound_aggregate(operation, world, bindings)
    if version is not None:
        return {"expected_version": version}
    if operation.view_key.startswith("apps.events.judging.views_results."):
        if "result" not in world.objects:
            return {"expected_version": 0}
        world.objects["result"].refresh_from_db()  # setup writers advanced it after the world held the row
        return {"expected_version": world.objects["result"].version}
    if operation.view_key.startswith("apps.events.judging.views_definitions.") and operation.method == "POST":
        return {"expected_version": 0}
    if operation.view_key.startswith("apps.events.submissions.") and "submission" in world.objects:
        world.objects["submission"].refresh_from_db()  # submit/triage in setup bumped the stored row
        return {"expected_version": world.objects["submission"].version}
    from tests.census.adapters.d02_contracts import receipt_contract
    from tests.census.adapters.d02_references import ReferenceContract
    from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
    try:
        contract = receipt_contract(operation.view_key, operation.method)
    except UnsupportedAdapter:
        contract = None
    if isinstance(contract, ReferenceContract):
        # Programme commands version their child aggregate, not the parent
        # Event. A missing creation/state contract remains a named gap below.
        from tests.census.adapters.d02_versions import reference_version
        return {"expected_version": reference_version(operation, world, bindings)}
    # An event version is supplied only when the product's route catalogue says
    # pk identifies that event. Other aggregates keep their own fixture debt.
    from tests.census.adapters.d02_dispatch import _owner_model
    if _owner_model(operation) == "events.Event":
        world.objects["event"].refresh_from_db()
        return {"expected_version": world.objects["event"].version}
    return {}
