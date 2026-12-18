"""Reviewed D09 plan-compiler projections: each holds on today's source and refuses on drift."""
import ast
import inspect
import textwrap
from types import SimpleNamespace

import pytest
from rest_framework import serializers as s

from apps.boxes.models import QrCode
from apps.encryption import events_admission
from apps.hardware_requests import notifications_p2
from apps.inventory.models import Category
from apps.makerspaces.capability_eligibility import configuration_feature_enabled
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.public_page_contract import validate_text_tree
from apps.operations.views_stocktake_discipline import PolicySerializer, ScheduleSerializer
from tests.census.corpus_census_D09 import UNKNOWN
from tests.census.generated_corpus_census_D09 import corpus
from tests.census.generated_recursion_census_D09 import finite_recursion, prove_feature_chain, prove_text_tree
from tests.census.generated_reviews_census_D09 import (
    graph_bound, implementation, lifecycle_born_in_default, literal, project_decorator, root_decoder,
)
from tests.census.generated_source_census_D11 import Site, SourceGap

pytestmark = pytest.mark.area_api_contract
key = 5  # a module global that shares a name with a parameter below


def parsed(source):
    return next(node for node in ast.parse(textwrap.dedent(source)).body if isinstance(node, ast.FunctionDef))


def test_reviewed_recursive_helpers_have_a_live_finiteness_proof_and_other_recursion_stays_refused():
    assert finite_recursion(validate_text_tree) is True
    assert finite_recursion(configuration_feature_enabled) is True

    def unreviewed(value):
        return unreviewed(value)
    assert finite_recursion(unreviewed) is False


def test_text_tree_proof_refuses_a_recursion_that_no_longer_shrinks_or_gains_a_call():
    base = inspect.getsource(validate_text_tree)
    for broken in (base.replace("validate_text_tree(child)", "validate_text_tree(value)"),
                   base.replace("value.values()", "[value]"),
                   base.replace("    elif isinstance(value, list):", "    elif isinstance(value, list):\n        open('x')")):
        with pytest.raises(SourceGap):
            prove_text_tree(validate_text_tree, parsed(broken))


def test_feature_chain_proof_refuses_a_cyclic_registry_and_a_changed_recursion():
    source = inspect.getsource(configuration_feature_enabled)
    with pytest.raises(SourceGap, match="expected three recursive calls"):
        prove_feature_chain(configuration_feature_enabled, parsed(source.replace(
            'configuration_feature_enabled(makerspace, "loans.enabled")', "True")))
    scope = dict(configuration_feature_enabled.__globals__)
    scope["FEATURES"] = {"a": SimpleNamespace(requires_features=("b",)), "b": SimpleNamespace(requires_features=("a",))}
    with pytest.raises(SourceGap, match="cycle"):
        prove_feature_chain(SimpleNamespace(__globals__=scope), parsed(source))


def code_of(outer, name):
    return [item for item in outer.__code__.co_consts if inspect.iscode(item) and item.co_name == name]


def test_reviewed_wrappers_are_admitted_through_the_generic_projection_and_a_non_wrapper_refuses():
    wrappers = code_of(notifications_p2.safe_adapter, "guarded") + code_of(events_admission.strict_entry, "wrapped")
    assert len(wrappers) >= 2
    for code in wrappers:
        project_decorator(code)
    namespace = {}
    exec(compile("def wrapper():\n    pass\n", "/work/backend/apps/example/decorators.py", "exec"), namespace)
    with pytest.raises(SourceGap, match="application decorator needs its own effect projection"):
        project_decorator(namespace["wrapper"].__code__)

    def plain(): pass
    assert implementation(plain) is plain


def test_fstring_constants_resolve_only_from_a_bound_parameter():
    def sample(key):
        return f"membership.{key}"
    node = next(item for item in ast.walk(parsed(inspect.getsource(sample))) if isinstance(item, ast.JoinedStr))
    site = Site(sample, node, ())
    assert literal(site, node, {"key": "guest_pass"}) == "membership.guest_pass"
    with pytest.raises(SourceGap, match="literal/registry constant required"):
        literal(site, node, {})
    with pytest.raises(SourceGap, match="literal/registry constant required"):
        literal(site, node, {"key": object()})
    sample.__globals__["key"] = key
    with pytest.raises(SourceGap, match="literal/registry constant required"):
        literal(site, node, {"key": key})  # indistinguishable from the module global


def writes_status(row):
    row.status = "revoked"


def test_lifecycle_models_are_born_in_default_only_while_no_graph_function_writes_state():
    assert lifecycle_born_in_default(QrCode, []) is True
    assert lifecycle_born_in_default(MakerspaceMembership, []) is True
    assert lifecycle_born_in_default(Category, []) is False
    assert lifecycle_born_in_default(QrCode, [(SimpleNamespace(function=writes_status), None, {})]) is False


def test_root_decoders_are_default_strict_or_refused():
    class Custom(s.Serializer):
        def to_internal_value(self, value):
            return super().to_internal_value(value)
    assert root_decoder(s.Serializer) is None
    assert root_decoder(ScheduleSerializer) == "strict"
    with pytest.raises(SourceGap, match="custom root decoder"):
        root_decoder(Custom)


def test_strict_root_refuses_unknown_and_read_only_keys_while_default_roots_discard_them():
    strict = {probe.label: probe for probe in corpus(PolicySerializer(partial=True), transport="browser")}
    assert strict["unknown"].errors == {UNKNOWN: ["invalid"]}
    assert strict["deep:object"].errors in ({"child": ["invalid"]}, None)
    plain = {probe.label: probe for probe in corpus(s.Serializer(partial=True), transport="browser")}
    assert plain["unknown"].errors is None


def test_graph_bound_is_reviewed_per_owner_and_defaults_closed():
    reviewed = SimpleNamespace(__module__="apps.events.views_website_admin", __name__="EventWebsiteView")
    other = SimpleNamespace(__module__="apps.events.views_website_admin", __name__="NewUnreviewedView")
    assert graph_bound(reviewed) == 384
    assert graph_bound(other) == 96


def make_site(function, node):
    return Site(function, node, ())


def feature_on(makerspace, flag):
    return makerspace and platform_enabled(makerspace, f"membership.{flag}")


def platform_enabled(makerspace, name):
    return True


def test_negative_feature_predicates_resolve_through_a_reviewed_and_wrapper_only():
    from tests.census.generated_reviews_census_D09 import negative_feature
    from tests.census.generated_source_census_D11 import reference

    def refuse(makerspace, flag):
        if not feature_on(makerspace, flag):
            raise ValueError
    scope = {"feature_on": feature_on, "flag": "guest_pass"}
    predicate = next(node for node in ast.walk(parsed(inspect.getsource(refuse))) if isinstance(node, ast.If)).test
    sentinel = platform_enabled
    # not the real feature_enabled: the wrapper's conjunct names platform_enabled, so the shape is refused.
    assert negative_feature(make_site(refuse, predicate), predicate, scope, object(), reference) == (False, None)
    shaped, gate = negative_feature(make_site(refuse, predicate), predicate, scope, sentinel, reference)
    assert (shaped, gate) == (True, "membership.guest_pass")
    unbound = negative_feature(make_site(refuse, predicate), predicate, {"feature_on": feature_on}, sentinel, reference)
    assert unbound == (True, None)  # the key is not bound: the gate stays unresolved and the caller refuses


def test_docs_root_is_classified_for_every_write_verb_and_the_poses_delete_stays_an_input_mount():
    """pytest elides the middle of the long `missing_complete_D09_http_cases` repr, so the tail of the LATER
    `asserted_*` lists (where docs-root lives) reads like a continuation of the missing list. Pin the truth."""
    from tests.census.adapters.d09_inputs import classified_inventory
    from tests.census.adapters.d09_non_drf import non_drf_operations
    fields, bodyless, protocols, missing = classified_inventory()
    docs = {op.key for op in non_drf_operations() if op.view_key == "config.urls.docs_root"}
    assert {key.split()[0] for key in docs} == {"POST", "PUT", "PATCH", "DELETE"}
    assert docs <= {op.key for op in (*bodyless, *protocols)} and not docs & set(missing)
    prefix = "DELETE /api/v1/admin/adapter-bindings/<uuid:pk>/poses"
    assert not [op for op in (*bodyless, *protocols) if op.key.startswith(prefix)]
    assert [op for op in fields if op.key.startswith(prefix)] or [key for key in missing if key.startswith(prefix)]
    # it decodes PoseKeySerializer(request.data): a real input mount, never classified bodiless
