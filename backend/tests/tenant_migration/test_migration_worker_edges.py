"""Every scheduled task says how it meets a frozen space (backend-B08 F6)."""
from apps.tenant_migration.source_gate_guards import validate_task_coverage


def test_every_scheduled_task_declares_how_it_meets_a_frozen_space():
    validate_task_coverage()
