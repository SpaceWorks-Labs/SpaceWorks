"""``migrate`` ends with one line that names its time and peak memory (no database needed)."""

from io import StringIO
from types import SimpleNamespace

from django.core.management import load_command_class
from django.db.models.signals import pre_migrate

from apps.operations.management.commands import migrate as command_module


def _closing(monkeypatch, usage, *, verbosity=1, applied=3):
    monkeypatch.setattr(command_module, "resource", usage)
    command = load_command_class("apps.operations", "migrate")
    out = StringIO()
    command.stdout._out = out
    command.verbosity, command._started = verbosity, applied
    command.report_cost(125.4)
    return out.getvalue()


def test_the_closing_line_names_the_time_and_the_peak_memory(monkeypatch):
    linux = SimpleNamespace(RUSAGE_SELF=0, getrusage=lambda who: SimpleNamespace(ru_maxrss=1_300_480))
    assert _closing(monkeypatch, linux) == "Database migrations took 2 min 5 s, peak memory 1270 MiB.\n"
    assert _closing(monkeypatch, None) == "Database migrations took 2 min 5 s.\n"  # Windows
    assert _closing(monkeypatch, linux, verbosity=0) == ""
    assert _closing(monkeypatch, linux, applied=0) == ""  # nothing to apply, --plan and --check


def test_handle_ends_with_that_line(monkeypatch):
    def fake_handle(self, *args, **options):
        self.verbosity = options["verbosity"]
        pre_migrate.send(sender=None, plan=[("shop.0001_initial", False)])
        self.migration_progress_callback("apply_start", "shop.0001_initial")
        self.migration_progress_callback("apply_success", "shop.0001_initial")

    monkeypatch.setattr(command_module.migrate.Command, "handle", fake_handle)
    monkeypatch.setattr(command_module, "resource", None)
    monkeypatch.setattr(pre_migrate, "receivers", [])
    monkeypatch.setattr(pre_migrate, "sender_receivers_cache", {}, raising=False)
    command = load_command_class("apps.operations", "migrate")
    out = StringIO()
    command.stdout._out = out
    command.handle(verbosity=1)
    lines = out.getvalue().splitlines()
    assert lines[0] == "  [1/1]  Applying shop.0001_initial... OK"
    assert lines[1:] == ["Database migrations took 0 min 0 s."]
    assert not any("pre-1.0 repair" in line for line in lines)
