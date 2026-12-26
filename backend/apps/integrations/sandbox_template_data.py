"""What a space-written template may read: plain data only, never a method (used by `sandbox_templates`)."""
import uuid
from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.template.base import BaseContext, Variable, VariableDoesNotExist
from django.utils.functional import Promise
from django.utils.safestring import SafeData

_DATE_ATTRIBUTES = frozenset({"year", "month", "day", "hour", "minute", "second"})


class _Data:
    """A context object holding data only: no methods, nothing printed."""

    def __init__(self, values):
        self.__dict__.update(values)

    def __str__(self):
        return ""

    __repr__ = __str__


def _plain(value):
    if value is None or isinstance(value, (SafeData, bool)):
        return value
    if isinstance(value, Promise):
        return str(value)
    if isinstance(value, str):
        return str.__str__(value)
    if isinstance(value, (int, float, Decimal, date, datetime, time, timedelta)):
        return value
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, (Mapping, SimpleNamespace)):
        items = value if isinstance(value, Mapping) else vars(value)
        return _Data({key: _plain(item) for key, item in items.items()
                      if isinstance(key, str) and not key.startswith("_")})
    return None  # anything else (a model, a service) is not data and is not exposed


class _DataVariable(Variable):
    """``a.b.c`` over plain data. Django's own lookup calls methods (``x.encode.hex``); this never does."""

    def _resolve_lookup(self, context):
        current = context
        for bit in self.lookups:
            try:
                if isinstance(current, (BaseContext, dict)):
                    current = current[bit]
                elif isinstance(current, _Data):
                    current = current.__dict__[bit]
                elif isinstance(current, (list, str)):
                    current = current[int(bit)]
                elif isinstance(current, date) and bit in _DATE_ATTRIBUTES:
                    current = getattr(current, bit)
                else:
                    raise KeyError(bit)
            except (KeyError, IndexError, ValueError, AttributeError):
                raise VariableDoesNotExist("Failed lookup for key [%s]", (bit,)) from None
        return current


def _restrict(value):
    """The same variable with the data-only lookup; constants are returned as they are."""
    return _DataVariable(value.var) if isinstance(value, Variable) else value
