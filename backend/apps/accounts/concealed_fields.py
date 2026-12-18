"""A related-id field that answers a missing or out-of-scope id with the canonical 404.

DRF's stock `PrimaryKeyRelatedField` turns "no such row in my queryset" into a field-keyed 400
`does_not_exist`. When the queryset is scoped to the addressed makerspace, that 400 is an oracle: a
foreign tenant's real id and a never-used id are indistinguishable only if both answer the same way,
and "400 on this field" tells the caller the field is a lookup. Decision 733/1084: the object does not
exist for this caller, so raise the same `NotFound` an unknown path id raises. A genuinely malformed
value (a string where an integer belongs) stays an ordinary 400.
"""

from rest_framework import serializers
from rest_framework.exceptions import NotFound


class ConcealedPrimaryKeyRelatedField(serializers.PrimaryKeyRelatedField):
    def to_internal_value(self, data):
        try:
            return super().to_internal_value(data)
        except serializers.ValidationError as exc:
            if any(getattr(item, "code", None) == "does_not_exist" for item in exc.detail):
                raise NotFound() from None
            raise
