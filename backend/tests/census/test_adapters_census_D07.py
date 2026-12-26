"""Round-7 regressions for census review R1 findings 3-7 (decision 586)."""
from re import _constants as c
from types import SimpleNamespace

import pytest
from django.http import Http404
from rest_framework import serializers as s
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter

pytestmark = [pytest.mark.area_tenancy]
FORMS = {"intake": 1, "exit": 2}
BLOCKED = ("legacy",)
ATTENDEE = "attendee"


class Vocabulary(APIView):
    def get(self, request, pk, key):
        if key == "legacy":
            raise Http404
        if key in BLOCKED:
            raise NotFound()
        return Response()

    def put(self, request, pk, key):
        if key not in FORMS:
            raise Http404
        return Response()

    def patch(self, request, pk, key):
        if key != ATTENDEE:
            raise NotFound()
        return Response()

    def post(self, request, pk, key):
        if key == ATTENDEE:
            request.session_marker = True
        return Response()


def test_vocabulary_binds_only_values_an_accepting_check_admits():
    from tests.census.adapters.d07_selectors import selector_vocabulary
    # Finding 3(a): `== v: raise` and `in BLOCKED: raise` name REFUSED values.
    assert selector_vocabulary(Vocabulary.get, "key", Vocabulary) == ()
    assert selector_vocabulary(Vocabulary.put, "key", Vocabulary) == (("intake", "exit"),)
    assert selector_vocabulary(Vocabulary.patch, "key", Vocabulary) == ((ATTENDEE,),)
    assert selector_vocabulary(Vocabulary.post, "key", Vocabulary) == ((ATTENDEE,),)


class Staffed(APIView):
    authentication_classes = [object]


@pytest.mark.django_db
@pytest.mark.parametrize("transport,status,code", [
    ("browser", 404, "not_found"), ("native", 404, "not_found"), ("native", 403, "permission_denied"),
    ("browser", 400, "invalid"), ("browser", 409, "conflict"),
    ("browser", 500, "internal_error"), ("browser", 503, "unavailable")])
def test_home_control_refusal_is_a_named_gap_never_a_pass(monkeypatch, transport, status, code):
    from tests.census import inventory_census_D07
    from tests.census.assertions_census_D07 import ControlRefused, home_control
    # Finding 3(b): a binding the handler refuses early cannot let the probes pass.
    op = SimpleNamespace(cls=Staffed, bare_name="d07-r7-control", key=("d07-r7", "POST", "/x/"))
    from tests.census import assertions_census_D07
    monkeypatch.setattr(assertions_census_D07, "success_contract", lambda op: (200, None, ("id",)))
    monkeypatch.setattr(inventory_census_D07, "send", lambda *a, **k: SimpleNamespace(
        status_code=status, data={"detail": "x", "code": code}))
    with pytest.raises(ControlRefused):
        home_control(None, op, transport, body={}, bindings={})
    admitted = SimpleNamespace(status_code=200, data={"id": 1})
    monkeypatch.setattr(inventory_census_D07, "send", lambda *a, **k: admitted)
    assert home_control(None, op, transport, body={}, bindings={}) is admitted


class Mounted(APIView):
    action = "default"

    def post(self, request, pk):
        if self.action == "read":
            return Response(request.data)
        return Response()


def test_body_consumption_uses_the_mounted_initkwargs_not_the_class_default(monkeypatch):
    from tests.census.adapters import d07_inputs, d10_factory
    # Finding 4: `as_view(action="read")` reads the body; the class default does not.
    monkeypatch.setattr(d10_factory, "input_serializer", lambda *args: "input")
    inspector = SimpleNamespace(get_request_serializer=lambda: None)
    for callback, expected in ((Mounted.as_view(action="read"), "input"), (Mounted.as_view(), None)):
        operation = SimpleNamespace(callback=callback, method="POST", key=("d07-r7", "POST", "/m/"), name="m")
        assert d07_inputs.input_schema(operation, Mounted(), inspector, "/m/") == expected


class Empty(s.Serializer):
    pass


class Command(s.Serializer):
    reason = s.CharField()


class Other(s.Serializer):
    note = s.CharField()


def helper(request):
    return request


class Direct(APIView):
    def post(self, request):
        Empty(data=request.data).is_valid(raise_exception=True)
        return Response()


class ThroughAttribute(APIView):
    input_class = Command

    def post(self, request):
        self.input_class(data=request.data).is_valid(raise_exception=True)
        return Response()


class Forwarding(Direct):
    def post(self, request):
        Empty(data=request.data).is_valid(raise_exception=True)
        return Response(helper(request))


class Undocumented(Direct):
    def post(self, request):
        Empty(data=request.data).is_valid(raise_exception=True)
        Other(data=request.data).is_valid(raise_exception=True)
        return Response()


class Dynamic(Direct):
    def post(self, request):
        self.get_serializer_class()(data=request.data).is_valid(raise_exception=True)
        return Response()


def test_variant_selection_sees_every_constructor_or_keeps_the_gap():
    from tests.census.adapters.d07_reachable import select_variant
    # Finding 5: attribute constructors are seen; forwarding, an undocumented or an
    # unresolved constructor never lets the easier variant be chosen blindly.
    assert select_variant((Empty, Command), Direct.post, Direct) is Empty
    assert select_variant((Empty, Command), ThroughAttribute.post, ThroughAttribute) is Command
    for view in (Forwarding, Undocumented, Dynamic):
        assert select_variant((Empty, Command), view.post, view) is None, view


class Line(s.Serializer):
    a = s.CharField(required=False)
    b = s.CharField(required=False)

    def validate(self, attrs):
        if len(attrs) != 1:
            raise s.ValidationError("Give exactly one of a or b.")
        return attrs


class Order(s.Serializer):
    lines = Line(many=True)


@pytest.mark.django_db
def test_one_optional_walks_a_list_nested_non_field_error_path():
    from tests.census.adapters.d07_inputs import validated, walk_path
    # Finding 6: ("lines", 0) indexes the list container, then the child object.
    world = SimpleNamespace(space=None, actor=None, objects={})
    assert walk_path(Order(), {"lines": [{}]}, ("lines", 0))[1] == {}
    assert walk_path(Order(), {"lines": [{}]}, ("lines", "a")) == (None, None)
    operation = SimpleNamespace(key=("d07-r7", "POST", "/orders/"))
    body, validator = validated(Order, world, {"context": {}}, None, operation)
    assert list(body) == ["lines"] and len(body["lines"]) == 1 and list(body["lines"][0]) == ["a"]
    assert validator.validated_data["lines"][0].keys() == {"a"}


def test_negated_not_categories_generate_or_name_a_gap_never_re_error():
    from tests.census.adapters.d07_regex import matching, one
    # Finding 7: [^\D] is a digit, [^\W] a word character; unknown -> UnsupportedAdapter.
    assert matching(s.RegexField(r"^[^\D]{2}$"), "code") == "00"
    assert matching(s.RegexField(r"^[^\W]$"), "code") == "a"
    with pytest.raises(UnsupportedAdapter):  # [^\S] needs whitespace: no candidate, a named gap
        matching(s.RegexField(r"^[^\S]$"), "code")
    with pytest.raises(UnsupportedAdapter):
        one([(c.NEGATE, None), (c.CATEGORY, "census-unknown")])


def test_recorded_gates_only_count_checks_that_admitted_the_control():
    from tests.census.adapters.d07_authority import (
        ADMITTED, ALL, ANY, FILTER, FILTERED, IDENTITY, REFUSED, STANDING, OpaqueAuthority, RecordingActions,
        gates, verdict)
    # Round 7 role matrix: a failed (non-decisive) check is never a gate; grouped
    # makerspaces_for_actions calls are one FILTER; whole-set use is opaque.
    log = []
    actions = RecordingActions({"manage_events", "view_inventory"}, log)
    assert "manage_events" in actions and "edit_inventory" not in actions
    assert actions & {"manage_shop", "view_inventory"} and bool(actions)
    log += [(FILTER, frozenset({"view_finance"}), True, 7), (FILTER, frozenset({"manage_shop"}), False, 7),
            (FILTER, frozenset({"view_audit"}), True, None), (IDENTITY, frozenset(), False)]
    clauses = gates(log)
    assert clauses == {(ALL, frozenset({"manage_events"})), (ANY, frozenset({"manage_shop", "view_inventory"})),
                       (STANDING, frozenset()), (FILTER, frozenset({"view_finance", "manage_shop"})),
                       (FILTER, frozenset({"view_audit"}))}
    full = frozenset({"manage_events", "view_inventory", "manage_shop", "view_audit"})
    assert verdict(clauses, "custom", full) == ADMITTED
    assert verdict(clauses, "custom", full - {"view_audit"}) == FILTERED
    assert verdict(clauses, "event_manager", frozenset({"manage_events"})) == REFUSED
    with pytest.raises(UnsupportedAdapter, match="UNCLASSIFIED_ROLE_POLICY"):
        verdict(frozenset(), "member", frozenset())
    assert verdict({(IDENTITY, frozenset())}, "machine_manager", frozenset({"manage_machines"})) == REFUSED
    list(actions)
    with pytest.raises(OpaqueAuthority):
        gates(log)


def test_model_reference_resolves_conditional_querysets_and_related_managers():
    import ast
    from apps.events.models_website import EventPage, EventPageAsset
    from tests.census.adapters.d07_models import model_reference
    # Round 7: `X.objects.select_for_update() if lock else X.objects` names X; `page.assets`
    # is the RELATED model (binding the page's own pk there would bind the wrong row).
    namespace = {"EventPage": EventPage, "EventPageAsset": EventPageAsset}
    conditional = ast.parse("EventPage.objects.select_for_update() if lock else EventPage.objects").body[0].value
    assert model_reference(conditional, namespace, {}) is EventPage
    mixed = ast.parse("EventPage.objects if lock else EventPageAsset.objects").body[0].value
    assert model_reference(mixed, namespace, {}) is None
    assignments = {"page": ast.parse("EventPage.objects.get(pk=1)").body[0].value}
    assert model_reference(ast.parse("page.assets").body[0].value, namespace, assignments) is EventPageAsset
    assert model_reference(ast.parse("EventPage.objects").body[0].value, namespace, {}) is EventPage
    # `own | shared`: Django joins querysets of one model only; two different ones stay unknown.
    joined = ast.parse("rows | EventPage.objects.filter(pk=1)").body[0].value
    assert model_reference(joined, namespace, {}) is EventPage
    assert model_reference(ast.parse("EventPage.objects.all() | EventPageAsset.objects.all()").body[0].value, namespace, {}) is None
    from apps.machines.models import MachineType
    from apps.machines.views_member_type_guide import MemberTypeGuideView
    from tests.census.adapters.d07_source import selector_models
    assert selector_models(MemberTypeGuideView.get, "type_id", MemberTypeGuideView) == {MachineType}
