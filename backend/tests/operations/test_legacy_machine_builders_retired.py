"""line-operations-02-r2 F1: the legacy machine builders are gone, and every machine report is actor-scoped.

The v1 ``build_machine_usage`` / ``build_maintenance_activity`` were unregistered in round 1 but kept alive by census
pins; the maintenance one divided a single-currency total by a count that included unknown-currency logs. Only the
shared helpers stay in those modules, and every ``MANAGE_MACHINES`` builder in the registry must take ``actor``.
"""
import inspect

from apps.accounts import rbac
from apps.operations import reports_machine_usage, reports_maintenance
from apps.operations.report_registry import REPORT_DEFINITIONS


def test_legacy_machine_builders_are_deleted():
    assert not hasattr(reports_machine_usage, "build_machine_usage")
    for name in ("build_maintenance_activity", "_record", "_sort_key"):
        assert not hasattr(reports_maintenance, name), name
    for name in ("with_cost_currency", "maintenance_costs", "combine_costs", "cost_summary", "_space_today"):
        assert callable(getattr(reports_maintenance, name)), name


def test_every_machine_report_builder_accepts_actor():
    machine = [d for d in REPORT_DEFINITIONS if d.required_action == rbac.Action.MANAGE_MACHINES]
    assert machine
    for definition in machine:
        assert definition.passes_actor, definition.key
        assert "actor" in inspect.signature(definition.builder()).parameters, definition.key
