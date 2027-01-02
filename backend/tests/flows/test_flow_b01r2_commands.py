"""A second run of each new operator command changes nothing (backend-B01-r2 F11). No database."""
from io import StringIO

from django.core.management import call_command


def _run(name, **options):
    out = StringIO()
    call_command(name, stdout=out, **options)
    return out.getvalue()


def test_the_audit_action_reference_renders_the_same_twice(tmp_path):
    target = tmp_path / "reference.md"
    _run("audit_action_reference", output=str(target))
    first = target.read_bytes()
    _run("audit_action_reference", output=str(target))
    assert first and target.read_bytes() == first


def test_the_route_coverage_report_is_the_same_twice():
    first = _run("tenant_route_coverage")
    assert "UNCOVERED=" in first and _run("tenant_route_coverage") == first


def test_a_second_scratch_sweep_finds_nothing_left(monkeypatch):
    from apps.tenant_migration.management.commands import sweep_tenant_dump_scratch as command

    left = [2]

    def sweep_stale_staging():
        return left.pop() if left else 0

    monkeypatch.setattr(command, "sweep_stale_staging", sweep_stale_staging)
    monkeypatch.setattr(command, "sweep_stale_databases", lambda: 0)
    assert "sweep_stale_staging: 2" in _run("sweep_tenant_dump_scratch")
    assert "sweep_stale_staging: 0" in _run("sweep_tenant_dump_scratch")
