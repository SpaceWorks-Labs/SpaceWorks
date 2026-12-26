"""Every price-saving route documents `?price_drop_preview=1` and its answer (no database needed)."""
from decimal import Decimal
from types import SimpleNamespace

import pytest
from drf_spectacular.generators import SchemaGenerator

from apps.openapi_contract import schema as contract_schema
from apps.payments.price_drop import preview, schema
from apps.payments.price_drop.shares import Affected

NEW = {name.__name__.removesuffix("Serializer") for name in (
    schema.PriceDropPreviewSerializer, schema.PriceDropReportSerializer, schema.PriceDropItemSerializer,
    schema.PriceDropLeftOutSerializer, schema.PriceDropTotalSerializer,
    schema.PriceDropOtherCurrencySerializer, schema.PriceDropNotCoveredSerializer)}


def _generate():
    generator = SchemaGenerator()
    result = generator.get_schema(request=None, public=True)
    wrapped = {(path.replace("{pk}", "{id}"), method.lower()) for path, _regex, method, callback in generator.endpoints
               if getattr(getattr(callback.cls, method.lower(), None), preview.MARK, False)}
    return result, wrapped


@pytest.fixture(scope="module")
def schemas():
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(schema, "document_preview", lambda auto_schema, operation: None)
        without = _generate()[0]
    with_preview, wrapped = _generate()
    return without, with_preview, wrapped


def test_every_wrapped_method_documents_the_parameter_and_both_answers(schemas):
    without, result, wrapped = schemas
    assert len(wrapped) >= 7 and contract_schema.SpaceWorksAutoSchema
    documented = set()
    for path, operations in result["paths"].items():
        for method, operation in operations.items():
            if any(row["name"] == preview.PARAM for row in operation.get("parameters", [])):
                documented.add((path, method))
    assert documented == wrapped
    for path, method in wrapped:
        saved, answer = result["paths"][path][method]["responses"]["200"]["content"]["application/json"][
            "schema"]["oneOf"]
        assert saved == without["paths"][path][method]["responses"]["200"]["content"]["application/json"]["schema"]
        assert answer == {"$ref": "#/components/schemas/PriceDropPreview"}


def test_the_types_of_the_other_answers_do_not_change(schemas):
    without, result, _wrapped = schemas
    components = result["components"]["schemas"]
    assert NEW <= set(components)
    assert {name: row for name, row in components.items() if name not in NEW} == without["components"]["schemas"]


def test_the_documented_fields_are_the_ones_the_collector_returns():
    payment = SimpleNamespace(pk=1, currency="usd", amount=Decimal("30.00"))
    collector = preview.Collector()
    collector.items.append(Affected(area="bookings", item_type="booking", item_id=2, label="Room", payment=payment,
                                    before=Decimal("30"), after=Decimal("20"), difference=Decimal("10")))
    token = preview._ACTIVE.set(collector)
    try:
        preview.note_other_currency(payment, "booking", 3, "Room", Decimal("5"))
        preview.note_not_covered(payment, "registration", 4, "Class", Decimal("5"))
    finally:
        preview._ACTIVE.reset(token)
    _same_fields(schema.PriceDropReportSerializer(), collector.report())


def _same_fields(serializer, value):
    assert set(serializer.fields) == set(value), type(serializer).__name__
    for name, field in serializer.fields.items():
        if hasattr(field, "fields"):
            _same_fields(field, value[name])
        elif hasattr(getattr(field, "child", None), "fields"):
            assert value[name], name
            _same_fields(field.child, value[name][0])
