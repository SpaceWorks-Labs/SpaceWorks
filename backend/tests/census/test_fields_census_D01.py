"""Mounted-write x writable-field boundary census (decoder layer only).

Unresolved mappings/semantic fixtures fail plainly; they are not product xfails.
The companion HTTP enrollment test prevents this layer from certifying a route.
"""
from copy import deepcopy

from tests.census.adapters.d01_fieldless import fieldless_proof
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework import serializers as s
from rest_framework.settings import api_settings

from tests.census.adapters.d01_enrollment import input_factory
from tests.census.adapters.d01_factory import overlay
from tests.census.adapters.d01_json_schema import assert_boundaries, assert_finite, documented_body
from tests.census.adapters.d01_ancestors import complete_peers
from tests.census.adapters.d01_create_only import is_create_only
from tests.census.adapters.d01_classification import assert_no_input, classify
from tests.census.adapters.d01_nondrf import contract_for
from tests.census.adapters.d01_omission import assert_omission
from tests.census.adapters.d01_peer_overrides import apply_peers, blank_unapproved, context_for
from tests.census.adapters.d01_raw_inputs import raw_input_reason
from tests.census.adapters.d01_schema import same_schema
from tests.census.oracles_census_D01 import accepted_contract, assert_refusal, null_contract, refusal_contract
from tests.census.boundaries_census_D01 import (
    Boundary, INHERENT_DOMAINS, SAME, boundaries, declared_limits, finite_contract,
    require_semantic_oracle,
)
from tests.census.inventory_census_D01 import (
    EXEMPTIONS, count_inventory, decoder, field_label, operations, payload_at,
    schemas, value_at, writable_fields,
)

pytestmark = [pytest.mark.area_api_contract, pytest.mark.django_db]
OPERATIONS = operations()


@pytest.fixture(autouse=True)
def census_approved_network(settings):
    """Operator-approved origin and public DNS for the decoder layer, exactly as the factory boundary does.

    URL/SSRF validators still run; only the answer is deterministic and public (never a DNS query), and the one
    sample origin the shared sampler emits is operator-approved so a valid value reaches the bound being proven.
    """
    from unittest.mock import patch
    from tests.census.adapters.d07_factory import public_dns

    settings.WEB_TELEMETRY_ALLOWED_ORIGINS = sorted({*getattr(settings, "WEB_TELEMETRY_ALLOWED_ORIGINS", ()),
                                                     "https://example.com"})
    with patch("socket.getaddrinfo", side_effect=public_dns):
        yield


def variants_for(operation, factory):
    contract = classify(operation)
    if contract.kind == "no_input":
        assert_no_input(contract)
        return ()
    if contract.kind == "non_drf":
        assert contract_for(operation)
        return ()  # Exact HTTP assertion is parametrized in test_protocols_D01.
    if raw_input_reason(operation, contract) is not None:
        return ()  # signed/raw/hand-parsed body with no declared serializer field, proven in d01_raw_inputs.
    attempt = factory(operation)
    variants, errors = contract.variants, contract.errors
    # An actual runtime serializer/full valid body is an input adapter even if
    # spectacular cannot document it. D09's OpenAPI obligation remains separate.
    if errors == (("request_schema", "no_schema"),) and attempt.adapter is not None:
        variants = (*variants, ("factory:runtime", attempt.adapter.schema))
        errors = ()
    assert errors == (), (operation.key, "missing input mapping", errors, attempt.gap)
    assert variants, (operation.key, "needs serializer or exact reasoned exemption")
    return variants


def get_field(root, path):
    return dict(writable_fields(root))[path]


def decoded_path(root, path):
    """Track source aliases as well as external field names; never lose truncation."""
    from apps.admin_api.views_machine_jobs import _JobIdMap
    from apps.groupings.serializers import MemberGroupingsWriteSerializer
    from apps.hardware_requests.serializers_handover import IssueQuantitiesField

    current, output = root, []
    for part in path:
        if isinstance(part, int):
            current = current.child if hasattr(current, "child") else current.child_relation
            output.append(part)
        elif isinstance(current, s.DictField):
            integer_keys = isinstance(current, (_JobIdMap, IssueQuantitiesField)) or (
                isinstance(current.parent, MemberGroupingsWriteSerializer) and current.field_name == "values")
            output.append(int(part) if integer_keys else part)
            current = current.child
        else:
            current = current.fields[part]
            assert current.source != "*", (path, "flattened source requires a domain fixture")
            output.extend(current.source_attrs)
    return tuple(output)


def expected_error(root, path, code):
    """DRF 3.17 (requirements.txt:2) preserves indexed list errors as dicts."""
    # A mapping is the refusal as the field files it: one of its own keys (a null entry of a JSON mapping).
    codes = code if isinstance(code, dict) else list(code) if isinstance(code, tuple) else [code]
    if not path:
        return {api_settings.NON_FIELD_ERRORS_KEY: codes} if isinstance(root, s.ListSerializer) else codes
    part, rest = path[0], path[1:]
    if isinstance(root, s.ManyRelatedField):
        return codes  # ManyRelatedField.to_internal_value lets the child's error escape unindexed.
    if isinstance(root, (s.ListSerializer, s.ListField)):
        child = expected_error(root.child, rest, code)
        return {part: child}
    if isinstance(root, s.DictField):
        return {part: expected_error(root.child, rest, code)}
    return {part: expected_error(root.fields[part], rest, code)}


def comparable(value):
    if isinstance(value, SimpleUploadedFile):
        return value.name, value.size, value.content_type, value.file.getvalue()
    if isinstance(value, list):
        return [comparable(child) for child in value]
    if isinstance(value, dict):
        return {key: comparable(child) for key, child in value.items()}
    return value


def assert_field_case(field, case):
    """Field-level decode of a generic JSON/Dict size case (see ``Boundary.field_only``)."""
    from rest_framework.exceptions import ValidationError
    if case.code is not None:
        with pytest.raises(ValidationError) as failure:
            field.run_validation(deepcopy(case.value))
        assert failure.value.get_codes() == (list(case.code) if isinstance(case.code, tuple) else [case.code])
        return
    expected = case.value if case.expected is SAME else case.expected
    assert comparable(field.run_validation(deepcopy(case.value))) == comparable(expected), case.label


def assert_case(variant, path, case, adapter=None):
    body = payload_at(path, deepcopy(case.value))
    kwargs = {}
    if adapter is not None:
        kwargs["context"] = adapter.context
        if same_schema(variant, adapter.schema):
            peers = complete_peers(decoder(variant, context=adapter.context), path, adapter.body,
                                   getattr(adapter, "world", None))
            body = overlay(peers, path, case.value)
            body = apply_peers(decoder(variant, context=adapter.context), path, body, case.value)
            body = blank_unapproved(decoder(variant, context=adapter.context), path, body)
            kwargs["context"] = context_for(variant, path, case.value, adapter.context)
            kwargs["instance"] = adapter.instance
            kwargs["partial"] = False
    # Versioned serializers inspect initial_data; to_internal_value does not set
    # it. DRF's normal Serializer(data=...) constructor does, even with partial.
    root = decoder(variant, data=body, **kwargs)
    field = get_field(root, path)
    if case.field_only:
        return assert_field_case(field, case)
    if case.code is not None:
        exception, status, expected, envelope = refusal_contract(
            root, path, case, expected_error(root, path, case.code))
        with pytest.raises(exception) as failure:
            with timezone.override("UTC"):
                root.to_internal_value(body)
        assert getattr(failure.value, "status_code", getattr(failure.value, "status", None)) == status
        assert_refusal(failure.value, expected, envelope)
        return
    with timezone.override("UTC"):
        decoded = root.to_internal_value(body)
    actual = value_at(decoded, decoded_path(root, path))
    if case.expected is not SAME:
        expected = case.expected() if callable(case.expected) else case.expected
        assert comparable(actual) == comparable(expected), (path, case.label, "domain fixture decoded differently")
        return
    if case.value is None:
        assert actual == null_contract(root, path)
    elif isinstance(field, s.MultipleChoiceField):
        assert actual == set(case.value)
    elif isinstance(field, (s.DecimalField, s.IntegerField, s.FloatField, s.BooleanField)):
        assert actual == case.value
    else:
        expected = accepted_contract(root, path, case.value)
        assert comparable(actual) == comparable(expected), (path, case.label, "accepted boundary changed or truncated")


def test_resolver_census_and_exemptions_do_not_silently_drift(record_property):
    assert OPERATIONS
    live = {operation.key for operation in OPERATIONS}
    assert len(live) == len(OPERATIONS)
    assert set(EXEMPTIONS) <= live
    assert all(isinstance(reason, str) and reason.strip() and "\n" not in reason
               for reason in EXEMPTIONS.values())
    assert all(isinstance(reason, str) and reason.strip() and "\n" not in reason
               for reason in INHERENT_DOMAINS.values())
    for key, value in count_inventory().items():
        record_property("D01_" + key, value)


def test_bodyless_exemptions_still_have_the_cited_handler_contract():
    import ast
    import inspect
    import textwrap
    from rest_framework.mixins import DestroyModelMixin
    from apps.admin_api.views_categories import CategoryDetailView

    assert CategoryDetailView.destroy is DestroyModelMixin.destroy
    for operation in OPERATIONS:
        if operation.key not in EXEMPTIONS:
            continue
        cls = operation.callback.cls
        action = "destroy" if operation.method == "DELETE" else operation.method.lower()
        handlers = [getattr(cls, action)]
        if action == "destroy":
            handlers.append(cls.perform_destroy)
        for handler in handlers:
            tree = ast.parse(textwrap.dedent(inspect.getsource(handler)))
            # Output serializer.data is allowed; request.data would introduce a
            # new input obligation and invalidate the exact bodyless exemption.
            reads = [node for node in ast.walk(tree) if isinstance(node, ast.Attribute)
                     and node.attr == "data" and ast.unparse(node.value) in {"request", "self.request"}]
            inputs = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                      and any(keyword.arg == "data" for keyword in node.keywords)]
            assert reads == [], operation.key
            assert inputs == [], operation.key


@pytest.mark.parametrize("operation", OPERATIONS, ids=lambda operation: operation.key)
def test_every_mounted_write_has_an_input_boundary_adapter(operation, input_factory):
    if (document := documented_body(operation)) is not None:
        return assert_finite(operation, document)  # documented raw JSON-schema body (d01_json_schema)
    for name, variant in variants_for(operation, input_factory):
        root = decoder(variant)
        fields = tuple(writable_fields(root))
        if not fields:
            assert fieldless_proof(root), (operation.key, name, "bodyless writes need an explicit reason")
            continue
        missing = []
        for path, field in fields:
            # Parent serializers are traversed; their child fields own scalar limits.
            if isinstance(field, s.Serializer):
                continue
            if not finite_contract(field):
                missing.append((field_label(path), type(field).__name__, declared_limits(field)))
            else:
                require_semantic_oracle(field)
        assert missing == [], {"operation": operation.key, "serializer": name,
                               "missing_finite_or_semantic_contracts": missing}


@pytest.mark.parametrize("operation", OPERATIONS, ids=lambda operation: operation.key)
def test_every_declared_min_max_and_choice_is_accepted_and_outside_refused_exactly(operation, input_factory):
    if (document := documented_body(operation)) is not None:
        return assert_boundaries(operation, document)
    for name, variant in variants_for(operation, input_factory):
        prepared = input_factory.decoder(operation, variant)
        from apps.bookings.serializers_arrival import BookingCredentialSerializer
        from rest_framework.exceptions import NotFound
        root = decoder(variant)
        if type(root) is BookingCredentialSerializer:
            # Preserve the concealment regression for missing credentials;
            # serializers_arrival.py:10-15 deliberately returns 404/not_found.
            with pytest.raises(NotFound) as failure:
                root.to_internal_value({})
            assert failure.value.status_code == 404
            assert failure.value.get_codes() == "not_found"
        # The serializer's own context (makerspace/request) scopes its relation querysets, as in the real request.
        contextual = decoder(variant, context=prepared.adapter.context if prepared.adapter else {})
        for path, field in writable_fields(contextual):
            if is_create_only(root, path, prepared.adapter):
                continue  # refused on update by design; proven in test_create_only_census_D01
            for case in boundaries(field, world=input_factory.world):
                try:
                    assert_case(variant, path, case, prepared.adapter)
                except Exception as error:
                    error.add_note(f"D01 {operation.key}; {name}.{field_label(path)}; {case.label}")
                    if prepared.gap:
                        error.add_note(f"D01 decoder fixture gap: {prepared.gap}")
                    raise


@pytest.mark.parametrize("operation", OPERATIONS, ids=lambda operation: operation.key)
def test_every_optional_field_can_be_omitted_and_declared_empty_values_are_preserved(operation, input_factory):
    if (document := documented_body(operation)) is not None:
        return assert_boundaries(operation, document, omission=True)
    for name, variant in variants_for(operation, input_factory):
        prepared = input_factory.decoder(operation, variant)
        for path, field in writable_fields(decoder(variant)):
            if is_create_only(decoder(variant), path, prepared.adapter):
                continue  # refused on update by design; proven in test_create_only_census_D01
            if (getattr(field, "allow_blank", False) or field.allow_null) and not isinstance(field, s.Serializer):
                require_semantic_oracle(field)
            if getattr(field, "allow_blank", False) and not isinstance(field, s.MultipleChoiceField):
                # Empty is part of the declared contract even if min_length > 0.
                assert_case(variant, path, Boundary("blank", ""), prepared.adapter)
            if field.allow_null:
                assert_case(variant, path, Boundary("null", None), prepared.adapter)
            if path and not isinstance(path[-1], int) and not field.required:
                contextual = decoder(variant, context=prepared.adapter.context if prepared.adapter else {})
                assert_omission(variant, path, prepared.adapter, decoded_path(contextual, path),
                                world=input_factory.world)


def test_report_form_ticket_length_is_checked_before_token_parsing(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from rest_framework.exceptions import AuthenticationFailed
    from rest_framework_simplejwt.exceptions import TokenError

    from apps.operations import report_download_ticket

    parser = Mock(side_effect=TokenError("invalid token"))
    monkeypatch.setattr(report_download_ticket, "ReportDownloadToken", parser)
    for data in ({}, {"ticket": ""}, {"ticket": 7}, {"ticket": "x" * 4097}):
        with pytest.raises(AuthenticationFailed) as refused:
            report_download_ticket.ReportDownloadAuthentication().authenticate(SimpleNamespace(data=data))
        assert (refused.value.status_code, refused.value.get_codes()) == (401, "report_download_ticket_invalid")
    parser.assert_not_called()
    boundary = "x" * 4096
    with pytest.raises(AuthenticationFailed) as refused:
        report_download_ticket.ReportDownloadAuthentication().authenticate(SimpleNamespace(data={"ticket": boundary}))
    assert (refused.value.status_code, refused.value.get_codes()) == (401, "report_download_ticket_invalid")
    parser.assert_called_once_with(boundary)


def test_renewal_credit_review_checks_the_nested_id_list():
    from apps.admin_api.serializers_membership_plans import MembershipTermCancelSerializer

    max_id = 9223372036854775807
    for ids, expected_currency in (([], ""), ([1, max_id], "usd")):
        parsed = MembershipTermCancelSerializer(data={"credit_review": {"credit_ids": ids, "currency": "USD"}})
        assert parsed.is_valid(raise_exception=True)
        assert parsed.validated_data == {"credit_review": {"credit_ids": ids, "currency": expected_currency}}
    for ids, index, code in (([1, 1], None, "invalid"), ([0], 0, "min_value"),
                             ([max_id + 1], 0, "max_value")):
        parsed = MembershipTermCancelSerializer(data={"credit_review": {"credit_ids": ids, "currency": "usd"}})
        assert parsed.is_valid() is False
        assert set(parsed.errors) == {"credit_review"} and set(parsed.errors["credit_review"]) == {"credit_ids"}
        errors = parsed.errors["credit_review"]["credit_ids"]
        if index is not None:
            assert set(errors) == {index}
            errors = errors[index]
        assert [error.code for error in errors] == [code]


def test_kiosk_replay_issue_decodes_nested_evidence_and_requires_the_right_kind():
    from types import SimpleNamespace

    from apps.hardware_requests.replay_failures import ReplayFailure
    from apps.hardware_requests.replay_serializers import ReplayEnvelopeSerializer
    from tests.hardware_requests.replay_helpers import envelope

    body = envelope(SimpleNamespace(), kind="reviewed_issue", payload={"request_id": 1})
    body["evidence"] = {"evidence_type": "issue", "content_type": "IMAGE/JPEG", "size": 1}
    parsed = ReplayEnvelopeSerializer(data=body)
    assert parsed.is_valid(raise_exception=True)
    assert parsed.validated_data["evidence"] == {
        "evidence_type": "issue", "content_type": "image/jpeg", "size": 1, "size_bytes": None,
    }
    for evidence in (None, {**body["evidence"], "evidence_type": "return"}):
        with pytest.raises(ReplayFailure) as refused:
            ReplayEnvelopeSerializer(data={**body, "evidence": evidence}).is_valid(raise_exception=True)
        assert (refused.value.status, refused.value.code) == (400, "evidence_invalid")
