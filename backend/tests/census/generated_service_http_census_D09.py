"""Service-effect executor: the persistence of a service-backed mount is proven from EXECUTION.

Every probe runs against a committed world through the real JWT clients. Each outcome is judged by
whole-database snapshots (every product table plus audit), never by the response body:
  * decoder-invalid / wire-invalid / denied  -> the exact refusal and ZERO row or audit change anywhere;
  * the one baseline body                    -> exactly the declared table set (plus audit), the declared
                                                 audit rows, and the declared field values on the changed row;
  * decoder-valid variants                   -> either that same declared effect (subset of tables) or a typed
                                                 4xx refusal with zero changes - never a partial write or a 5xx.
"""
import json
from copy import deepcopy
from types import SimpleNamespace

from django.apps import apps
from django.core.cache import cache
from django.urls import resolve, reverse
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import JSONParser

from apps.audit.models import AuditLog
from tests.census.adapters.d09_construction import validated
from tests.census.adapters.d09_crud import assert_json, assert_json_rendered, field_codes
from tests.census.adapters.d09_factory import mounted_path
from tests.census.adapters.d09_schema import schema_view
from tests.census.generated_http_census_D09 import UnboundedJSONDefect, committed
from tests.census.generated_proofs_census_D11 import model_rows, prove_gates
from tests.census.generated_source_census_D11 import SourceGap
from tests.census.input_inventory_census_D09 import instantiate
from tests.census.support_census_D10 import snapshot

AUDIT = AuditLog._meta.label

# The reviewed service PATCH handlers opt into partial validation individually.
PATCH_PARTIAL = {
    "apps.admin_api.views_guest_pass_settings.DayPassProductDetailView": True,
    "apps.makerspaces.member_card_views.MemberCardOwnView": False,
    "apps.notifications.views_preferences.MemberPreferenceView": False,
}


def send(client, method, url, body):
    committed()
    cache.clear()
    data = b"" if body is None else body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
    return client.generic(method, url, data, content_type="application/json")


def state(effect):
    return SimpleNamespace(
        tables=snapshot(authenticated_read=True), audits=list(AuditLog.objects.order_by("pk").values()),
        rows={label: model_rows(apps.get_model(label)) for label in effect.tables})


def changed(before, after):
    return {key for key in after.keys() | before.keys() if before.get(key) != after.get(key)}


def assert_untouched(effect, before):
    after = state(effect)
    assert changed(before.tables, after.tables) == set(), changed(before.tables, after.tables)
    assert after.audits == before.audits


def per_transport(value, transport):
    """A declared refusal is one (status, code) tuple, or {transport: tuple} when the two clients are refused differently."""
    return value[transport] if isinstance(value, dict) else value


def untouched(before, after):
    """Byte-identical: every product table, every declared row and the audit log (nothing at all happened)."""
    return changed(before.tables, after.tables) == set() and after.audits == before.audits and after.rows == before.rows


def assert_effect(plan, world, body, before, response, exact):
    effect = plan.effect
    code = response.data.get("code")
    if effect.body_code:
        assert str(code).startswith(effect.body_code), response.data
        code = None
    assert (response.status_code, code) == (effect.status, None), response.data
    (assert_json_rendered if effect.json_rendered else assert_json)(response)
    after = state(effect)
    if effect.repeat_noop and not exact and untouched(before, after):
        return  # reviewed idempotent repeat: the same 2xx, no row moved, no audit written (the baseline stays exact above)
    moved, declared = changed(before.tables, after.tables), set(effect.tables) | {AUDIT}
    assert (moved == declared) if exact else (AUDIT in moved and moved <= declared), (sorted(moved), sorted(declared))
    prior = {row["id"] for row in before.audits}
    assert [row for row in after.audits if row["id"] in prior] == before.audits
    emitted = [row for row in after.audits if row["id"] not in prior]
    assert [(row["action"], row["actor_id"], row["makerspace_id"]) for row in emitted] == [
        (action, None if effect.public else world.actor.pk, world.space.pk if effect.audit_space else None) for action in effect.audit]
    for label, fields in effect.rows.items():
        model = apps.get_model(label)
        old, new = before.rows[label], model_rows(model)
        assert old.keys() <= new.keys(), f"{label}: rows vanished"
        touched = [pk for pk in new if old.get(pk) != new[pk]]
        assert (len(touched) == 1) if exact else (bool(touched) or effect.idempotent), (label, touched, response.data)
        if not touched:
            # Idempotent repeat: the stored row must ALREADY hold exactly the declared body values (never a value the
            # decoder would have refused that merely normalised to the old one), owned by the actor in this space.
            owned = [pk for pk, row in new.items() if all(
                row[model._meta.get_field(name).attname] == (world.actor if who == "actor" else world.space).pk
                for name, who in effect.scope.get(label, {}).items())]
            assert any(all(new[pk][model._meta.get_field(name).attname] == model._meta.get_field(name).to_python(body[key])
                           for name, key in fields.items() if isinstance(body, dict) and key in body) for pk in owned), (label, "idempotent value mismatch")
        for pk in touched:
            for name, expected in effect.after.get(label, {}).items():
                value = new[pk][model._meta.get_field(name).attname]
                assert (value is not None) if expected == "set" else (value == expected), (label, name, value)
            for name, key in fields.items():
                if isinstance(body, dict) and key in body:
                    column = model._meta.get_field(name)
                    assert new[pk][column.attname] == column.to_python(body[key]), (label, name)
            for name, who in effect.scope.get(label, {}).items():
                column = model._meta.get_field(name)
                assert new[pk][column.attname] == (world.actor if who == "actor" else world.space).pk, (label, name)


def prove_probe(plan, world, transport, probe, prepared, context, exact=False):
    effect, schema = plan.effect, plan.schema
    body = None if schema is None else {**deepcopy(prepared.body), **deepcopy(probe.change)}
    for name in probe.drop:
        body.pop(name, None)
    codes = None
    if schema is not None and probe.errors is None and probe.wire_code is None and probe.refusal is None:
        try:
            serializer = instantiate(schema, data=deepcopy(body), context=context, partial=prepared.serializer.partial)
            serializer.is_valid(raise_exception=True)
        except ValidationError as error:
            codes = error.get_codes()
            assert codes, f"{probe.label}: serializer refused without a typed code"
    raw = probe.raw(prepared) if callable(probe.raw) else probe.raw
    before = state(effect)
    try:
        response = send(world.clients[transport], prepared.method, prepared.url, body if raw is None else raw)
    except RecursionError as error:
        trace, default_parser = error.__traceback__, False
        while trace is not None:
            default_parser |= trace.tb_frame.f_code is JSONParser.parse.__code__
            trace = trace.tb_next
        if not probe.label.startswith("deep:") or not default_parser:
            raise
        assert_untouched(effect, before)
        raise UnboundedJSONDefect(f"{prepared.url}: {probe.label} must return its exact typed response") from error
    if probe.refusal is not None:
        assert (response.status_code, response.data.get("code")) == probe.refusal, response.data
    elif codes is not None or probe.errors is not None or probe.wire_code is not None:
        assert response.status_code == 400, response.data
        if probe.wire_code is not None:
            assert response.data["code"] == probe.wire_code
        else:
            assert field_codes(response.data) == (codes if codes is not None else probe.errors)
    elif exact or 200 <= response.status_code < 300:
        return assert_effect(plan, world, body, before, response, exact)
    else:
        assert 400 <= response.status_code < 500 and response.data is not None, (response.status_code, response.data)
    assert_untouched(effect, before)


def prove_denials(plan, world, transport, prepared):
    effect = plan.effect
    per = lambda value: per_transport(value, transport)  # noqa: E731

    # A public mount's caller IS anonymous: there is no anonymous/outsider/member refusal to prove (gates still are).
    denied = [] if effect.public else [("anonymous", world.anon, effect.anon)]
    if not effect.self_only and not effect.public:
        denied.append(("outsider", world.outsider_clients[transport], per(effect.outsider)))
    if plan.principal.kind == "staff":
        # A plain member of THIS space is not staff: refused by RBAC, never by luck of the space scope.
        denied.append(("member", world.member_clients[transport], per(effect.member)))
    for label, client, expected in denied:
        before = state(effect)
        response = send(client, prepared.method, prepared.url, prepared.body)
        assert (response.status_code, response.data.get("code")) == expected, (label, response.data)
        assert_untouched(effect, before)


def resolved(value, world):
    """A declared value may be a constant, a zero-argument callable, or a callable that reads the world (an id)."""
    import inspect

    if not callable(value):
        return value
    return value(world) if inspect.signature(value).parameters else value()


def bodyless_corpus():
    """The wire probes of a bodiless mount: a well-formed JSON body is ignored (exact baseline effect); a malformed one is
    refused by the platform parser (400 parse_error, zero change), exactly as on every body-taking mount."""
    from tests.census.corpus_census_D09 import MALFORMED_JSON, ROOT_CORPUS
    from tests.census.generated_corpus_census_D09 import Probe

    return (Probe("baseline"),
            *(Probe("root:" + label, raw=json.dumps(value, ensure_ascii=False).encode("utf-8")) for label, value in ROOT_CORPUS),
            *(Probe("wire:" + label, raw=raw, wire_code="parse_error") for label, raw in MALFORMED_JSON))


def _swap(url, old, new):
    if url.endswith(f"/{old}"):  # a mount without a trailing slash (PATCH day-pass-products/<id>)
        return f"{url[:-len(str(old))]}{new}"
    head, _, tail = url.rpartition(f"/{old}/")
    assert head, (url, old)
    return f"{head}/{new}/{tail}"


def prove_addressing(plan, world, transport, prepared, bindings):
    """An addressed row that is missing or owned by someone else is refused, byte-for-byte, with zero change."""
    effect, urls = plan.effect, []
    for key in effect.object_keys:
        urls.append((f"missing:{key}", _swap(prepared.url, bindings[key], 987654321)))
    if effect.foreign:
        foreign = effect.foreign(world)
        for key in effect.object_keys:
            urls.append((f"foreign:{key}", _swap(prepared.url, bindings[key], foreign[key])))
    for label, url in urls:
        # Body mounts (address_body) send their valid body to the swapped URL, so only the address differs.
        body = prepared.body if effect.address_body else None
        expected = per_transport(effect.missing if label.startswith("missing:") else effect.foreign_refusal, transport)
        before = state(effect)
        response = send(world.clients[transport], prepared.method, url, body)
        assert (response.status_code, response.data.get("code")) == expected, (label, response.data)
        assert_untouched(effect, before)


def prove_service(operation, plan, base, transport):
    from tests.census.adapters.d09_member_world import member_world
    from tests.census.adapters.d10_factory import PreparedRequest
    from tests.census.generated_corpus_census_D09 import corpus

    if plan.principal.kind not in {"member", "owner_object", "staff"} and not (plan.principal.kind == "public" and plan.effect.public):
        raise SourceGap(f"{operation.key}: {plan.principal.kind} service mounts need their own denial world")
    world = member_world(base)
    if plan.principal.kind == "staff":
        # The seeded staff actor drives the mount; the world's plain member becomes the same-space denial principal.
        world.member, world.member_clients = world.actor, world.clients
        world.actor, world.clients = base.actor, base.clients
    if plan.effect.public:
        # AllowAny mount: both transports are plain anonymous clients; the seeded member stays available to the setup.
        from rest_framework.test import APIClient

        world.member, world.actor = world.actor, None
        world.clients = {name: APIClient() for name in world.clients}
    for client in (*world.clients.values(), *world.outsider_clients.values()):
        if plan.effect.public and client in world.clients.values():
            continue
        probe = client.get(reverse("auth-me"))
        assert probe.status_code == 200, probe.data
    bindings = plan.effect.setup(world) if plan.effect.setup else {}
    path = mounted_path(operation, world, bindings=bindings)
    if plan.schema is None:
        context, body, checked, specs = None, None, None, bodyless_corpus()
    else:
        view, _inspector = schema_view(operation, actor=world.actor, kwargs=resolve(path).kwargs)
        view.swagger_fake_view = False
        getter = getattr(view, "get_serializer_context", None)
        context = getter() if callable(getter) else {"request": view.request, "view": view, "format": None}
        partial = PATCH_PARTIAL[operation.view_key] if operation.method == "PATCH" else False
        options = {"instance": None, "context": context, "partial": partial}
        body, checked = validated(plan.schema, world, options, {key: resolved(value, world) for key, value in plan.effect.values.items()}, operation)
        specs = tuple(corpus(checked, transport=transport, world=world))
    prepared = PreparedRequest(SimpleNamespace(client=world.clients[transport]), operation.method, path, body, checked)
    assert specs[0].label == "baseline" and len({probe.label for probe in specs}) == len(specs)
    prove_probe(plan, world, transport, specs[0], prepared, context, exact=True)
    prove_denials(plan, world, transport, prepared)
    if plan.schema is None or plan.effect.address_body:
        prove_addressing(plan, world, transport, prepared, bindings)
    if plan.gates:
        prove_gates(plan, SimpleNamespace(prepared=prepared), world)
    defects = []
    for probe in specs[1:]:
        try:
            if plan.schema is None and probe.wire_code is None:
                # A bodiless mount ignores every body, so each wire probe must have the EXACT baseline effect on a
                # freshly seeded row (a repeat on the consumed row would legitimately do nothing).
                fresh = plan.effect.setup(world) if plan.effect.setup else {}
                again = PreparedRequest(prepared.world, prepared.method, mounted_path(operation, world, bindings=fresh), None, None)
                prove_probe(plan, world, transport, probe, again, context, exact=True)
                continue
            prove_probe(plan, world, transport, probe, prepared, context)
        except UnboundedJSONDefect as error:
            defects.append(str(error))
    if defects:
        raise UnboundedJSONDefect("; ".join(defects))
