"""Decision 944/954 service-effect executor extensions: each opt-in is proven AND a wrong declaration still fails.

Every extension is an explicit `Effect` field whose default is today's behaviour. These are executor self-tests
(no product mount): the failure cases are the point, because a declaration that cannot fail proves nothing.
"""
import importlib.util
import json
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db import models
from rest_framework import serializers as s
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response

from tests.census import generated_service_http_census_D09 as executor
from tests.census.adapters.d09_crud import assert_json, assert_json_rendered
from tests.census.generated_reviews_census_D09 import REVIEWED_GRAPH_BOUNDS, graph_bound
from tests.census.generated_service_census_D09 import declared_projection, prove_projections
from tests.census.generated_service_effects_census_D09 import EFFECTS, Effect
from tests.census.generated_source_census_D09 import graph
from tests.census.generated_source_census_D11 import SourceGap

pytestmark = pytest.mark.area_api_contract
BASE = {"audit": ("x.done",), "tables": ("inventory.InventoryWatch",)}
OP = SimpleNamespace(key="POST /x/", view_key="apps.census_fake_graph.FakeView", method="POST")


def effect(**extra):
    return Effect(**{**BASE, **extra})


def rendered(data, status=200):
    response = Response(data, status=status)
    response.accepted_renderer, response.accepted_media_type, response.renderer_context = JSONRenderer(), "application/json", {}
    return response.render()


# --- 1. helper-graph budget ---------------------------------------------------------------------------------------
@pytest.fixture
def fake_graph(tmp_path):
    """A real importable `apps.*` module whose root invokes one helper 100 times (the walk counts invocations)."""
    calls = "\n".join("    leaf()" for _ in range(100))
    source = (
        "from rest_framework import serializers as s\n\n\n"
        "def leaf():\n    return 1\n\n\n"
        f"def root():\n{calls}\n\n\n"
        "class Built(s.Serializer):\n    pass\n\n\n"
        "class Other(s.Serializer):\n    pass\n\n\n"
        "def build(request):\n    serializer = Built(data=request.data)\n    return serializer\n\n\n"
        "class FakeView:\n    pass\n")
    path = tmp_path / "census_fake_graph.py"
    path.write_text(source, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("apps.census_fake_graph", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["apps.census_fake_graph"] = module
    spec.loader.exec_module(module)
    yield module
    sys.modules.pop("apps.census_fake_graph", None)


def test_declared_graph_bound_is_bounded_and_explicit():
    assert effect().graph_bound == 0
    assert effect(graph_bound=200).graph_bound == 200
    for refused in (96, 50, 769, 5000, -1):
        with pytest.raises(ValueError, match="graph_bound"):
            effect(graph_bound=refused)


def test_graph_walk_refuses_at_96_until_the_owner_declares_a_wider_bound(fake_graph, monkeypatch):
    cls = fake_graph.FakeView
    with pytest.raises(SourceGap, match="exceeds 96 functions"):
        graph((fake_graph.root,), cls)
    monkeypatch.setitem(EFFECTS, "apps.census_fake_graph.FakeView|POST", effect(graph_bound=128))
    assert len(graph((fake_graph.root,), cls)) >= 100  # every invocation is still walked and recorded
    monkeypatch.setitem(EFFECTS, "apps.census_fake_graph.FakeView|POST", effect(graph_bound=99))
    with pytest.raises(SourceGap, match="exceeds 99 functions"):  # a declared owner that outgrows its bound refuses again
        graph((fake_graph.root,), cls)


def test_graph_bound_never_lowers_a_reviewed_owner_and_defaults_closed(monkeypatch):
    reviewed_owner = next(iter(REVIEWED_GRAPH_BOUNDS))
    module, _, name = reviewed_owner.rpartition(".")
    monkeypatch.setitem(EFFECTS, reviewed_owner + "|POST", effect(graph_bound=100))
    assert graph_bound(SimpleNamespace(__module__=module, __name__=name)) == REVIEWED_GRAPH_BOUNDS[reviewed_owner]
    assert graph_bound(SimpleNamespace(__module__="apps.nobody", __name__="Undeclared")) == 96


# --- 2. serializer-constructor / custom save / lifecycle projections ----------------------------------------------
def test_projection_routing_is_off_by_default():
    assert declared_projection(SimpleNamespace(view_key="a.B", method="POST")) is False


def test_custom_save_and_lifecycle_projections_are_re_read_from_the_live_models():
    who = SimpleNamespace(kind="member")
    consent = effect(tables=("makerspaces.GuardianConsent",), custom_save=("makerspaces.GuardianConsent",))
    prove_projections(OP, consent, None, (), who)
    credit = effect(tables=("makerspaces.VolunteerCredit",), lifecycle=("makerspaces.VolunteerCredit",), sources=("a.b",))
    prove_projections(OP, credit, None, (), who)
    plain = apps.get_model("inventory.InventoryWatch")
    assert plain.save is models.Model.save and not any(f.name in {"state", "status"} for f in plain._meta.concrete_fields)
    with pytest.raises(SourceGap, match="does not override save"):
        prove_projections(OP, effect(custom_save=("inventory.InventoryWatch",)), None, (), who)
    with pytest.raises(SourceGap, match="no state/status choice field"):
        prove_projections(OP, effect(lifecycle=("inventory.InventoryWatch",), sources=("a.b",)), None, (), who)
    with pytest.raises(SourceGap, match="owning workflow"):
        prove_projections(OP, effect(tables=("makerspaces.VolunteerCredit",), lifecycle=("makerspaces.VolunteerCredit",)),
                          None, (), who)


def test_serializer_constructor_projection_needs_exactly_one_real_construction(fake_graph):
    who, cls = SimpleNamespace(kind="member"), fake_graph.FakeView
    calls = graph((fake_graph.build,), cls)
    claim = effect(serializer_ctor=True)
    prove_projections(OP, claim, fake_graph.Built, calls, who)
    with pytest.raises(SourceGap, match="builds the request serializer 0 times"):
        prove_projections(OP, claim, fake_graph.Other, calls, who)
    with pytest.raises(SourceGap, match="one concrete request serializer"):
        prove_projections(OP, claim, None, calls, who)
    assert issubclass(fake_graph.Built, s.Serializer)


# --- 3. idempotent repeat with no audit and no row change -----------------------------------------------------------
def snapshot_state(tables=None, audits=None, rows=None):
    return SimpleNamespace(tables=tables or {"t": 1}, audits=audits or [], rows=rows or {})


@pytest.fixture
def fake_state(monkeypatch):
    """assert_effect reads the database through `state`; the self-tests feed it the after-snapshot instead."""
    queue = []
    monkeypatch.setattr(executor, "state", lambda declared: queue.pop(0))
    return queue


def call(spec, exact, before, after, queue, response=None):
    queue.append(after)
    world = SimpleNamespace(actor=SimpleNamespace(pk=1), space=SimpleNamespace(pk=2))
    return executor.assert_effect(SimpleNamespace(effect=spec), world, {}, before, response or rendered({"ok": True}), exact)


def test_repeat_noop_accepts_only_a_byte_identical_audit_free_variant(fake_state):
    same = snapshot_state()
    call(effect(repeat_noop=True), False, same, snapshot_state(), fake_state)
    # default stays exactly as before: a 2xx variant that writes no audit is a failure
    with pytest.raises(AssertionError):
        call(effect(), False, same, snapshot_state(), fake_state)
    # the baseline keeps its audit even when the declaration opts in
    with pytest.raises(AssertionError):
        call(effect(repeat_noop=True), True, same, snapshot_state(), fake_state)
    # a "repeat" that moved a table without writing audit is the exact bug the check exists to catch
    with pytest.raises(AssertionError):
        call(effect(repeat_noop=True), False, same, snapshot_state(tables={"t": 2}), fake_state)
    # ... and so is one that rewrote a declared row in place
    label = "inventory.InventoryWatch"
    with pytest.raises(AssertionError):
        call(effect(repeat_noop=True), False, snapshot_state(rows={label: {1: {"a": 1}}}),
             snapshot_state(rows={label: {1: {"a": 2}}}), fake_state)
    # a wrong status is refused before the no-op branch is considered
    with pytest.raises(AssertionError):
        call(effect(repeat_noop=True), False, same, snapshot_state(), fake_state, rendered({"ok": True}, status=201))


def test_repeat_noop_is_for_body_mounts_only():
    with pytest.raises(ValueError, match="repeat_noop"):
        effect(repeat_noop=True, bodyless=True)


# --- 4. per-transport missing/foreign outcome for object_keys -------------------------------------------------------
@pytest.fixture
def addressing(monkeypatch):
    sent = []

    def fake_send(client, method, url, body):
        sent.append((url, body))
        return SimpleNamespace(status_code=403, data={"code": "permission_denied"})

    monkeypatch.setattr(executor, "send", fake_send)
    monkeypatch.setattr(executor, "state", lambda declared: snapshot_state())
    return sent


def run_addressing(spec, transport):
    plan = SimpleNamespace(effect=spec)
    prepared = SimpleNamespace(url="/api/things/5/act/", method="POST", body={"a": 1})
    world = SimpleNamespace(clients={transport: object()})
    executor.prove_addressing(plan, world, transport, prepared, {"pk": 5})


def test_missing_outcome_defaults_to_404_and_can_differ_per_transport(addressing):
    assert effect().missing == (404, "not_found")
    split = effect(object_keys=("pk",), missing={"browser": (404, "not_found"), "native": (403, "permission_denied")})
    run_addressing(split, "native")  # the fake refuses 403/permission_denied
    with pytest.raises(AssertionError):  # the browser declaration still demands 404 not_found
        run_addressing(split, "browser")
    with pytest.raises(AssertionError):  # undeclared (default) stays 404 not_found for both
        run_addressing(effect(object_keys=("pk",)), "native")


def test_body_mounts_address_only_when_declared_and_send_their_body(addressing):
    declared = effect(object_keys=("pk",), address_body=True, missing=(403, "permission_denied"))
    run_addressing(declared, "browser")
    assert addressing == [("/api/things/987654321/act/", {"a": 1})]
    del addressing[:]
    run_addressing(effect(object_keys=("pk",), missing=(403, "permission_denied")), "browser")
    assert addressing == [("/api/things/987654321/act/", None)]  # default: no body is sent
    with pytest.raises(ValueError, match="address_body"):
        effect(address_body=True)


# --- 5. JSON comparison on the rendered response ----------------------------------------------------------------------
def test_rendered_json_comparison_accepts_raw_datetimes_but_stays_strict():
    payload = {"at": datetime(2026, 11, 19, 12, 0, tzinfo=timezone.utc), "n": 3}
    response = rendered(payload)
    with pytest.raises(AssertionError):  # the strict default cannot compare a raw datetime in response.data
        assert_json(response)
    assert_json_rendered(response)
    tampered = rendered({"n": 3})
    tampered.content = json.dumps({"n": 4}).encode()
    with pytest.raises(AssertionError):
        assert_json_rendered(tampered)
    wrong_type = rendered({"n": 3})
    wrong_type["Content-Type"] = "text/html"
    with pytest.raises(AssertionError):
        assert_json_rendered(wrong_type)
    assert effect().json_rendered is False


# --- 6. public (anonymous) principals ---------------------------------------------------------------------------------
def test_public_declaration_needs_a_public_source_principal_and_no_staff_surface():
    claim = effect(public=True)
    prove_projections(OP, claim, None, (), SimpleNamespace(kind="public"))
    with pytest.raises(SourceGap, match="public declared but the source principal is member"):
        prove_projections(OP, claim, None, (), SimpleNamespace(kind="member"))
    with pytest.raises(ValueError, match="public mount"):
        effect(public=True, actions=("manage_members",))


def test_an_undeclared_public_mount_is_still_a_named_gap():
    plan = SimpleNamespace(principal=SimpleNamespace(kind="public"), effect=effect())
    with pytest.raises(SourceGap, match="public service mounts need their own denial world"):
        executor.prove_service(SimpleNamespace(key="POST /x/"), plan, None, "browser")


def test_a_public_mount_audits_with_no_actor(fake_state):
    spec = effect(public=True)
    before = SimpleNamespace(tables={spec.tables[0]: 1, executor.AUDIT: 1}, audits=[], rows={})
    after = SimpleNamespace(tables={spec.tables[0]: 2, executor.AUDIT: 2},
                            audits=[{"id": 1, "action": "x.done", "actor_id": None, "makerspace_id": 2}], rows={})
    fake_state.append(after)
    world = SimpleNamespace(actor=None, space=SimpleNamespace(pk=2))
    executor.assert_effect(SimpleNamespace(effect=spec), world, {}, before, rendered({"ok": True}), False)
    # the same snapshot is wrong for a non-public declaration (an authenticated actor must own the audit row)
    fake_state.append(after)
    with pytest.raises(AssertionError):
        executor.assert_effect(SimpleNamespace(effect=effect()), SimpleNamespace(actor=SimpleNamespace(pk=1), space=world.space),
                               {}, before, rendered({"ok": True}), False)


def test_addressing_swap_handles_mounts_without_a_trailing_slash():
    assert executor._swap("/api/x/5/y/", 5, 9) == "/api/x/9/y/"
    assert executor._swap("/api/x/5", 5, 9) == "/api/x/9"
    with pytest.raises(AssertionError):
        executor._swap("/api/x/6/y/", 5, 9)
