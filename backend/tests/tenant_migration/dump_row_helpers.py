"""Made-up raw rows for the rules of a dump."""
from django.apps import apps


def mark(field):
    kind = field.get_internal_type()
    if kind == "BooleanField":
        return True
    if field.is_relation or "Integer" in kind or kind.endswith("AutoField"):
        return 9
    return "2027-01-01T00:00:00Z" if kind.startswith("Date") else "marked"


def raw_row(label, **values):
    fields = apps.get_model(label)._meta.concrete_fields
    return {**{field.attname: field.get_default() if field.has_default() else None for field in fields}, **values}
