"""line-operations-01-r2 F3: the dev scripts pass the demo-seed opt-in per call, never as a stack default.

``seed_e2e`` and ``seed_showcase`` refuse to run unless ``DEBUG=True`` and ``SPACEWORKS_ALLOW_DEMO_SEED=true``.
``dev.sh e2e`` must hand that opt-in to its one seed call, and no compose file or env example may set it,
or every container of a real stack would accept a demo seed.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OPT_IN = "SPACEWORKS_ALLOW_DEMO_SEED"


def test_dev_sh_seed_call_carries_the_explicit_opt_in():
    source = (ROOT / "scripts/dev.sh").read_text(encoding="utf-8")
    calls = [line for line in source.splitlines() if "manage.py seed_e2e" in line and not line.lstrip().startswith("#")]
    assert calls, "dev.sh no longer seeds the e2e tenant"
    for line in calls:
        assert re.search(r"(^|\s)-e\s+" + OPT_IN + r"=true\s", line), line


def test_no_stack_default_enables_demo_seeding():
    files = sorted(ROOT.glob("docker-compose*.yml")) + sorted(ROOT.glob(".env*.example")) + sorted((ROOT / "deploy").rglob("*.yml"))
    assert files
    offenders = [str(path.relative_to(ROOT)) for path in files if OPT_IN in path.read_text(encoding="utf-8")]
    assert offenders == []


def test_readme_capture_script_documents_the_opt_in():
    source = (ROOT / "scripts/readme/capture-staff-dashboards.mjs").read_text(encoding="utf-8")
    assert f"-e {OPT_IN}=true" in source and "seed_showcase" in source
