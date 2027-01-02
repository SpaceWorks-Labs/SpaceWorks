"""The engineer docs stay true to the repository (aud-docs-dev F3-F7, F10)."""
import os
import re
from functools import lru_cache
from pathlib import Path

import pytest

from .route_facts import registered_tasks

ROOT = Path(__file__).resolve().parents[3]
SOURCE_MAPS = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "docs").glob("SOURCE-MAP*.md"))
MAINTAINED = ["ARCHITECTURE.md", ".github/DEVELOPMENT.md", ".github/CONTRIBUTING.md", "docs/DEV-WORKFLOW.md",
              "docs/PROJECT-STATUS.md", "docs/TESTING-BY-AREA.md",
              "docs/project/contributing.md", *SOURCE_MAPS]
SUFFIX = r"(?:py|tsx?|mjs|cjs|sh|ya?ml|json|md|css)"
GONE = re.compile(r"\b(removed|gone|retired|deleted|no longer|replaced)\b", re.I)


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


SKIP = {".git", ".claude", ".venv", "node_modules", "__pycache__", "dist", "coverage", "staticfiles"}


@lru_cache
def path_index():
    """Every path suffix in the repository, read from disk because the test runner has no usable .git."""
    index = {}
    for folder, names, files in os.walk(ROOT):
        base = Path(folder).relative_to(ROOT).parts
        names[:] = [n for n in names if n not in SKIP and ":" not in n and (base or n != "handover")]
        for file in files:
            parts = (*base, file)
            for i in range(len(parts)):
                index.setdefault("/".join(parts[i:]), []).append("/".join(parts))
    return index


def test_setup_guide_lists_every_required_key():
    block = re.search(r"```env\n(.*?)```", read(".github/DEVELOPMENT.md"), re.S)[1]
    names = set(re.findall(r"^([A-Z_]+)=", block, re.M))
    script = read("scripts/ci/throwaway_keys.py")
    keys = re.findall(r'"([A-Z_]+_KEY)"', script) + re.findall(r'f"([A-Z_]+)=', script)
    assert len(keys) >= 4
    assert set(keys) <= names, "throwaway_keys.py prints a key the setup guide leaves out"
    guide = read(".github/DEVELOPMENT.md")
    assert "throwaway_keys.py" in guide
    # r2 F4: without this the seeded superadmin cannot sign in from the frontend's address.
    assert "PLATFORM_STAFF_ORIGINS" in names
    assert {"AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"} <= names and "db minio createbuckets" in guide
    # Ubuntu and WSL2 have no `python` until a virtual environment is active.
    before_venv = guide[:guide.index("source .venv/bin/activate")]
    assert re.findall(r"^python .*", before_venv, re.M) == []
    # Every system the guide supports is told how to install the package before it is used (r4 F4).
    install = guide[:guide.index("```bash\npython3 scripts/ci/throwaway_keys.py")]
    for step in ("Ubuntu, Debian and WSL2: `sudo apt install python3-cryptography`", "Fedora: `sudo dnf install",
                 "Arch: `sudo pacman -S python-cryptography`", "Git Bash: `python -m pip install cryptography`",
                 "macOS and any other Linux: use a virtual environment"):
        assert step in install, step
    # A stock Ubuntu has no venv module, and Homebrew's Python refuses pip outside one (PEP 668).
    direct_run = guide[guide.index("## Run the parts directly"):]
    assert "python3-venv" in direct_run[:direct_run.index("-m venv .venv")]
    assert "python3 -m pip install" not in guide
    for name in ("ARCHITECTURE.md", "docs/project/contributing.md"):
        assert "./scripts/dev.sh up --build" in read(name) and ".github/DEVELOPMENT.md" in read(name)


@pytest.mark.parametrize("name", MAINTAINED)
def test_no_stale_claims_about_the_test_suites(name):
    text = " ".join(read(name).split())
    for claim in ("test trees are local-only", "not the full test suites", "tests are local only",
                  "Edited test files are gitignored", "suites are not in Actions"):
        assert claim.lower() not in text.lower(), f"{name} says: {claim}"


@pytest.mark.parametrize("name", MAINTAINED)
def test_docs_do_not_send_readers_to_private_files(name):
    text = read(name)
    assert re.findall(r"\b(?:qrun4?|testlock)\.sh\b", text) == []
    assert re.findall(r"handover/(?:reports|queue|testlogs)\S*", text) == []


@pytest.mark.parametrize("name", MAINTAINED)
def test_line_citations_point_at_real_lines(name):
    wrong = []
    for path, lines in re.findall(rf"`([\w./@-]+\.{SUFFIX}):(\d[\d,-]*)`", read(name)):
        last = max(map(int, re.findall(r"\d+", lines)))
        files = path_index().get(path, [])
        if not any(last <= len(read(f).splitlines()) for f in files if (ROOT / f).is_file()):
            wrong.append(f"{path}:{lines}")
    assert wrong == []


def test_architecture_cites_names_not_lines():
    assert re.findall(rf"`[^`]+\.{SUFFIX}:\d[^`]*`", read("ARCHITECTURE.md")) == []


@pytest.mark.parametrize("name", ["ARCHITECTURE.md", *SOURCE_MAPS])
def test_paths_in_the_maps_exist(name):
    missing = []
    for paragraph in read(name).split("\n\n"):
        if GONE.search(paragraph):  # a sentence about a removed file may still name it
            continue
        missing += [p for p in re.findall(rf"`((?:[\w@.-]+/)*[\w@-][\w@.-]*\.{SUFFIX})`", paragraph)
                    if p not in path_index()]
    assert missing == []


@pytest.mark.parametrize("folder", ["backend/apps", "frontend/src/features"])
def test_every_folder_is_in_a_source_map(folder):
    maps = "".join(map(read, SOURCE_MAPS))
    names = {p.split("/")[len(folder.split("/"))] for ps in path_index().values() for p in ps
             if p.startswith(folder + "/") and p.count("/") > folder.count("/") + 1}
    assert sorted(n for n in names if f"{n}/" not in maps) == []


def test_the_size_rule_is_stated_as_the_check_enforces_it():
    text = read("CLAUDE.md")
    assert "No backend or frontend source file may exceed 300 lines" in " ".join(text.split())
    assert "ALLOWLIST: dict[str, str] = {}" in read("scripts/ci/check_rules.py")
    assert "files over 300 lines" not in text and "exceed 300 lines:**" not in text


def test_every_scheduled_task_is_in_the_background_jobs_page():
    from django.conf import settings

    page = read("docs/architecture/background-jobs.md")
    missing = [entry["task"] for entry in settings.CELERY_BEAT_SCHEDULE.values()
               if entry["task"] not in page
               and "`" + re.sub(r"^apps\.\w+\.", "", entry["task"]) + "`" not in page]
    assert missing == []


def job_rows(page):
    """`apps.<app>.<task>` for each table row under an app heading."""
    return [f"apps.{app}.{task}" for app, body in re.findall(r"^### (\w+)\n(.*?)(?=^### |\Z)", page, re.M | re.S)
            for task in re.findall(r"^\| `([\w.]+)` \|", body, re.M)]


def test_every_row_of_the_background_jobs_page_is_a_real_task():
    rows = job_rows(read("docs/architecture/background-jobs.md"))
    assert len(rows) > 50
    assert [row for row in rows if row not in registered_tasks()] == []
    assert job_rows("### payments\n\n| `tasks.gone` | daily |\n") == ["apps.payments.tasks.gone"]
