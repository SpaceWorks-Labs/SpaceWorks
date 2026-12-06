"""D07 inventory programme report: prints the open items per obligation (run with -s; asserts nothing red)."""
import pytest

from tests.census.inv_open_sets_D07 import (
    app_of, open_operations, open_path_slots, open_related_declarations, open_scalar_reads,
    open_serializer_relations, open_tenantless_staff, permission_names, route_kind, surface,
)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy]


def line(*parts):
    print("INV|" + "|".join(str(part) for part in parts))


def test_report_open_items():
    from apps.makerspaces.origin_scope_routes import MODEL_LOOKUPS
    from tests.census.adapters.d07_source import selector_models
    from tests.census.adapters.d07_source import mounted_view  # noqa: F401
    slots = open_path_slots()
    line("COUNT", "slots", len(slots))
    for op, conv, name in slots:
        models = ""
        cls = op.cls
        if cls is not None and getattr(op.callback, "cls", None) is not None:
            try:
                handler = getattr(cls, getattr(op.callback, "actions", {}).get(op.method.lower(), op.method.lower()))
                models = ",".join(sorted(m._meta.label for m in selector_models(handler, name, cls)))
            except Exception as exc:  # report, never fail
                models = "ERR:" + type(exc).__name__
        line("slot", app_of(op), route_kind(op), surface(op), conv, name, op.method, op.path, op.bare_name in MODEL_LOOKUPS, models)
    ops = open_operations()
    line("COUNT", "ops", len(ops), "without_tier_b", len(open_operations(tier_b=False)))
    for op in ops:
        line("op", app_of(op), route_kind(op), surface(op), op.method, op.path, "+".join(permission_names(op)))
    staffless = open_tenantless_staff()
    line("COUNT", "tenantless", len(staffless))
    for op in staffless:
        line("tl", app_of(op), surface(op), op.method, op.path)
    related = open_related_declarations()
    line("COUNT", "related", len(related))
    for item in related:
        line("rel", *item)
    scalar = open_scalar_reads()
    line("COUNT", "scalar", len(scalar))
    for item in scalar:
        line("scalar", *item)
    relations, errors = open_serializer_relations()
    line("COUNT", "serializer", len(relations), "errors", len(errors))
    for item in relations:
        line("ser", *item)
