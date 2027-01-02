"""OpenAPI of `?price_drop_preview=1`: the parameter and the other 200 answer.

`previewable` marks the method it wraps and the project schema class calls `document_preview`
for every operation, so a new price-saving route documents its preview without doing anything.
The serializers only describe `preview.Collector.report`; nothing is serialized through them.
"""

from rest_framework import serializers

from apps.payments.price_drop.preview import MARK, PARAM, PREVIEW_PARAMETER


class PriceDropItemSerializer(serializers.Serializer):
    area = serializers.CharField(help_text="bookings, events, machines or membership.")
    item_type = serializers.CharField()
    item_id = serializers.IntegerField()
    label = serializers.CharField()
    starts_at = serializers.DateTimeField(allow_null=True)
    timezone = serializers.CharField(help_text="The clock `starts_at` is read on; may be empty.")
    payment_id = serializers.IntegerField()
    currency = serializers.CharField()
    paid = serializers.CharField()
    before = serializers.CharField()
    after = serializers.CharField()
    difference = serializers.CharField()
    case_id = serializers.IntegerField(allow_null=True, help_text="Always null in a preview.")


class PriceDropLeftOutSerializer(serializers.Serializer):
    item_type = serializers.CharField()
    item_id = serializers.IntegerField()
    label = serializers.CharField()
    payment_id = serializers.IntegerField()
    currency = serializers.CharField()
    amount = serializers.CharField()


class PriceDropTotalSerializer(serializers.Serializer):
    currency = serializers.CharField()
    difference = serializers.CharField()


class PriceDropOtherCurrencySerializer(serializers.Serializer):
    count = serializers.IntegerField()
    currencies = serializers.ListField(child=serializers.CharField())
    items = PriceDropLeftOutSerializer(many=True)


class PriceDropNotCoveredSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    items = PriceDropLeftOutSerializer(many=True)


class PriceDropReportSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    truncated = serializers.BooleanField()
    items = PriceDropItemSerializer(many=True)
    totals = PriceDropTotalSerializer(many=True)
    other_currency = PriceDropOtherCurrencySerializer(help_text="Paid items in another currency: never compared.")
    not_covered = PriceDropNotCoveredSerializer(help_text="Money above the new price that no refund case reaches.")


class PriceDropPreviewSerializer(serializers.Serializer):
    price_drop = PriceDropReportSerializer()


def document_preview(auto_schema, operation):
    """Add the preview parameter and its answer to an operation whose method is `previewable`."""
    if not getattr(getattr(auto_schema.view, auto_schema.method.lower(), None), MARK, False):
        return
    parameters = operation.setdefault("parameters", [])
    if not any(row["name"] == PARAM for row in parameters):
        parameters.append({"in": "query", "name": PARAM, "schema": {"type": "boolean"},
                           "description": PREVIEW_PARAMETER.description})
    preview = auto_schema.resolve_serializer(PriceDropPreviewSerializer(), "response").ref
    for media in operation["responses"]["200"]["content"].values():
        media["schema"] = {"oneOf": [media["schema"], preview]}
