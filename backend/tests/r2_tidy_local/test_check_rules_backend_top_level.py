"""scripts/ci/check_rules.py rule 5: nothing stray directly under backend/ (aud-docs-dev F11)."""
import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("check_rules", REPO / "scripts/ci/check_rules.py")
rules = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rules)


def test_a_stray_probe_file_is_refused_and_known_entries_pass():
    paths = ["backend/x.json", "backend/out/probe.txt", "backend/apps/audit/services.py", "backend/manage.py", "docs/a.md"]
    assert rules.stray_backend_entries(paths) == ["backend/out/probe.txt", "backend/x.json"]


def test_the_probe_output_is_gone_and_every_allowed_name_exists():
    assert not (REPO / "backend/x.json").exists()
    assert [name for name in sorted(rules.BACKEND_TOP_LEVEL) if not (REPO / "backend" / name).exists()] == []
