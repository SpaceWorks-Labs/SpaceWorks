"""Resolver-wide parser contracts; distinct from authenticated handler proof.

Every DRF write is enrolled, including bodyless commands and aliases. Parsing a
well-formed scalar is allowed here; the decoder/HTTP census must reject it later.
No authentication, permission, tenant gate or product exception handler is patched.
"""
import json

import pytest
from drf_spectacular.generators import SchemaGenerator
from rest_framework.exceptions import ParseError, UnsupportedMediaType
from rest_framework.parsers import JSONParser
from rest_framework.test import APIRequestFactory

from tests.census.corpus_census_D09 import DEEP_ARRAY_JSON, DEEP_JSON, MALFORMED_JSON, ROOT_CORPUS
from tests.census.input_inventory_census_D09 import operations
from tests.census.adapters.d09_depth import decoder_accepts

pytestmark = pytest.mark.area_api_contract
DRF_WRITES = tuple(op for op in operations() if hasattr(op.callback, "cls"))
DEEP_ACCEPTED = decoder_accepts(DEEP_JSON)


def request_for(operation, body):
    view = SchemaGenerator().create_view(operation.callback, operation.method)
    raw = APIRequestFactory().generic(operation.method, "/", body,
                                      content_type="application/json")
    return view.initialize_request(raw)


def json_parser(operation):
    request = request_for(operation, b"{}")
    return request.negotiator.select_parser(request, request.parsers)


def parse(operation, body):
    return request_for(operation, body).data


def assert_parse_error(operation, body):
    with pytest.raises(ParseError) as failure:
        parse(operation, body)
    assert failure.value.status_code == 400
    assert failure.value.get_codes() == "parse_error"


def deep_parameters():
    for operation in DRF_WRITES:
        parser = json_parser(operation)
        marks = ()
        if not DEEP_ACCEPTED and isinstance(parser, JSONParser) and type(parser).parse is JSONParser.parse:
            marks = pytest.mark.xfail(strict=True, raises=RecursionError,
                reason="CENSUS-D09-1: default JSONParser does not type interpreter depth exhaustion")
        yield pytest.param(operation, id=operation.key, marks=marks)


@pytest.mark.parametrize("operation", DRF_WRITES, ids=lambda op: op.key)
def test_each_write_parser_has_an_explicit_media_contract(operation):
    parser = json_parser(operation)
    if parser is None:
        with pytest.raises(UnsupportedMediaType) as failure:
            parse(operation, b"{}")
        assert failure.value.status_code == 415
        assert failure.value.get_codes() == "unsupported_media_type"
    else:
        # A custom media adapter must acquire its own exact corpus oracle.
        assert isinstance(parser, JSONParser), (operation.key, type(parser))


@pytest.mark.parametrize("operation", DRF_WRITES, ids=lambda op: op.key)
def test_each_json_write_rejects_every_malformed_wire_payload_exactly(operation):
    if json_parser(operation) is None:
        with pytest.raises(UnsupportedMediaType) as failure:
            parse(operation, MALFORMED_JSON[0][1])
        assert (failure.value.status_code, failure.value.get_codes()) == (415, "unsupported_media_type")
        return
    for label, body in MALFORMED_JSON:
        assert_parse_error(operation, body)


@pytest.mark.parametrize("operation", DRF_WRITES, ids=lambda op: op.key)
def test_each_json_write_preserves_unicode_and_scalar_types_before_validation(operation):
    parser = json_parser(operation)
    if parser is None:
        with pytest.raises(UnsupportedMediaType) as failure:
            parse(operation, b"null")
        assert (failure.value.status_code, failure.value.get_codes()) == (415, "unsupported_media_type")
        return
    for label, value in ROOT_CORPUS:
        decoded = parse(operation, json.dumps(value, ensure_ascii=False).encode("utf-8"))
        assert type(decoded) is type(value), (operation.key, label)
        assert decoded == value, (operation.key, label)


@pytest.mark.parametrize("operation", tuple(deep_parameters()))
def test_each_json_write_has_an_exact_deep_nesting_contract(operation):
    if json_parser(operation) is None:
        with pytest.raises(UnsupportedMediaType) as failure:
            parse(operation, DEEP_JSON)
        assert (failure.value.status_code, failure.value.get_codes()) == (415, "unsupported_media_type")
        return
    # JSONParser.parse delegates valid JSON to json.load; there is no 2,048-level
    # refusal contract. r1-04 recorded 1,629 successful decodes, not 500s.
    if not DEEP_ACCEPTED:
        assert_parse_error(operation, DEEP_JSON)
        return
    decoded = parse(operation, DEEP_JSON)
    for _depth in range(2048):
        assert type(decoded) is dict
        assert tuple(decoded) == ("child",)
        decoded = decoded["child"]
    assert type(decoded) is int
    assert decoded == 0


def test_login_ip_guard_treats_deep_arrays_as_an_absent_identifier():
    from apps.accounts.ip_guard_middleware import _identifier

    # Below the middleware's 16 KiB inspection limit; a larger object body would
    # exercise only its size shortcut and miss this independent raw-json decoder.
    request = APIRequestFactory().generic("POST", "/api/v1/auth/login", DEEP_ARRAY_JSON,
                                          content_type="application/json")
    # ip_guard_middleware._identifier explicitly returns empty for a non-dict.
    assert _identifier(request) == ""
