"""D02 replay support on the shared D06/D09/D10 serializer factory.

One field sampler, resolver bridge and seeded world serve every census. This
module adds immutable operation identities, declared header keys and validation
of changed intent. Construction is not behavioral coverage: HTTP assertions and
domain response oracles must still exist in the calling census.
"""
from copy import deepcopy
from dataclasses import dataclass, replace
from types import SimpleNamespace
from uuid import UUID, uuid4

from django.db import connection

from tests.census.adapters.d09_factory import mounted_path, seeded_world
from tests.census.adapters.d10_factory import prepare
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter, World
from tests.census.input_inventory_census_D09 import instantiate

KEYS = frozenset({"operation_id", "idempotency_key", "client_command_id"})


def identities(value, path=()):
    """Keep nested batch operation IDs as well as top-level IDs unchanged."""
    result = {}
    if isinstance(value, dict):
        for name, child in value.items():
            if name in KEYS:
                result[(*path, name)] = str(child)
            result.update(identities(child, (*path, name)))
    elif isinstance(value, list):
        for offset, child in enumerate(value):
            result.update(identities(child, (*path, offset)))
    return result


def world_for(space, actor, **objects):
    """Attach an existing domain seed to real browser/native JWT transports."""
    from apps.accounts import mfa_policy
    from apps.accounts.staff_identity import has_staff_role
    from tests.accounts.mfa_helpers import enrolled
    from tests.census.inventory_census_D07 import clients_for

    staff = has_staff_role(actor, space.pk)
    if staff:
        factor, _ = enrolled(actor)
        mfa_policy.stamp(actor, factor)
    clients = clients_for(actor, space)
    from apps.makerspaces.models import MakerspaceMembership
    if not staff and not MakerspaceMembership.objects.filter(
            user=actor, makerspace=space, status="active").exists():
        # Account-only guardians/guests use the path's tenant. Optional native
        # selection would wrongly claim membership (origin_scope.py:98-106).
        native = clients["native"]
        native.credentials(**{key: value for key, value in native._credentials.items()
                              if key != "HTTP_X_MAKERSPACE_ID"})
    return World(space, actor, {"makerspace": space, "user": actor, **objects}, clients)


@dataclass
class ReplayRequest:
    prepared: object
    headers: dict
    telemetry: object = None

    @property
    def body(self):
        return self.prepared.body

    def send(self):
        # Freeze the caller's original input across retries; the API client or
        # a caller inspecting a response cannot mutate the next request's body.
        pending = len(connection.run_on_commit)
        def sender():
            return getattr(self.prepared.world.client, self.prepared.method.lower())(
                self.prepared.url, deepcopy(self.body), format="json", **self.headers)
        response = self.telemetry.send(sender) if self.telemetry is not None else sender()
        # A real request commits these activity-cache markers before a retry.
        # TestCase isolation holds them until rollback, otherwise each request
        # queues another marker despite no new activity row. Execute ONLY these
        # two cache writers; leave every callback queued for exact effect checks.
        cache_writers = {
            ("apps.accounts.device_activity", "record_device_activity.<locals>.remember"),
            ("apps.accounts.channel_activity", "_record_web_session_day.<locals>.<lambda>"),
        }
        for _savepoints, callback, _robust in connection.run_on_commit[pending:]:
            if (getattr(callback, "__module__", None), getattr(callback, "__qualname__", None)) in cache_writers:
                callback()
        return response

    def effects(self):
        """Track exact native heartbeat and separately counted HTTP telemetry."""
        from tests.census.effects_census_D02 import effects
        return effects(native_grant=self.prepared.world.native_grant, telemetry=self.telemetry)

    def changed(self, changes):
        """Validate another intent, changing explicit field paths, never its key."""
        if self.prepared.serializer is None:
            raise UnsupportedAdapter("A declared bodyless operation has no changed-body case")
        body = deepcopy(self.body)
        for path, value in changes.items():
            parts = (path,) if isinstance(path, str) else path
            parent = body
            for part in parts[:-1]:
                parent = parent[part]
            parent[parts[-1]] = value
        if identities(body) != identities(self.body):
            raise UnsupportedAdapter("Changed intent must preserve every operation identity")
        validator = instantiate(self.prepared.serializer, data=body,
                                context=self.prepared.serializer.context, partial=False)
        if not validator.is_valid():
            raise UnsupportedAdapter(f"Changed intent fails the route serializer: {validator.errors!r}")
        return ReplayRequest(replace(self.prepared, body=body, serializer=validator), dict(self.headers), self.telemetry)


def prepare_replay(world, url, method="POST", *, transport="browser", values=None):
    if transport not in {"browser", "native"} or transport not in world.clients:
        raise UnsupportedAdapter(f"Missing supported transport: {transport}")
    context = SimpleNamespace(space=world.space, actor=world.actor, objects=world.objects,
                              client=world.clients[transport], native_grant=None)
    if transport == "native":
        from rest_framework_simplejwt.tokens import AccessToken
        authorization = context.client._credentials["HTTP_AUTHORIZATION"]
        token = AccessToken(authorization.removeprefix("Bearer "))
        context.native_grant = UUID(str(token["device_grant_id"]))
    prepared = prepare(context, url, method, values=values)
    if prepared.serializer is None:
        from django.urls import resolve
        from tests.census.adapters.d09_schema import schema_view
        from tests.census.input_inventory_census_D09 import Operation
        match = resolve(url)
        cls = match.func.cls
        operation = Operation(url, method, cls.__module__ + "." + cls.__qualname__, match.func, match.view_name)
        _view, inspector = schema_view(operation, actor=world.actor, kwargs=match.kwargs)
        return keyed_request(prepared, inspector=inspector)
    return keyed_request(prepared)


def keyed_request(prepared, *, inspector=None):
    """Preserve full validation and header/body identity on either factory path."""
    fields = getattr(prepared.serializer, "fields", {})
    optional_keys = {name: str(uuid4()) for name in KEYS
                     if name in fields and name not in prepared.body and not fields[name].read_only}
    if optional_keys:
        body = {**prepared.body, **optional_keys}
        validator = instantiate(prepared.serializer, data=body,
                                context=prepared.serializer.context, partial=False)
        if not validator.is_valid():
            raise UnsupportedAdapter(f"Operation keys fail the route serializer: {validator.errors!r}")
        prepared = replace(prepared, body=body, serializer=validator)
    inspector = inspector or prepared.serializer.context["view"].schema
    parameters = inspector.get_override_parameters()
    keyed = any(getattr(parameter, "name", "").lower() == "idempotency-key"
                and getattr(parameter, "location", None) == "header" for parameter in parameters)
    headers = {}
    # ProgrammeView.input enforces this header even where its schema does not
    # document parameters. Sending the matching UUID preserves that real gate.
    if keyed or isinstance(prepared.body, dict) and "operation_id" in prepared.body:
        # Header/body equality is required by saved-details.OwnerView.command.
        body = prepared.body if isinstance(prepared.body, dict) else {}
        key = body.get("operation_id") or body.get("idempotency_key") or str(uuid4())
        headers["HTTP_IDEMPOTENCY_KEY"] = str(key)
    return ReplayRequest(prepared, headers)


def prepare_operation(operation, world, *, transport="browser", bindings=None, values=None):
    """Every real mount can use this entrypoint; missing facts stay named gaps."""
    url = mounted_path(operation, world, bindings=bindings)
    return prepare_replay(world, url, operation.method, transport=transport, values=values)


__all__ = ["UnsupportedAdapter", "identities", "prepare_operation", "prepare_replay", "seeded_world", "world_for"]
