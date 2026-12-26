"""The web half of the affected-test selector (scripts/affected_tests.py, which re-exports it)."""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

# Code that nearly everything runs through, and the test setup itself: only the full run is honest.
SHARED = re.compile(
    r"^(backend/(config/|requirements[^/]*\.txt$|Dockerfile$|conftest\.py$|manage\.py$|pytest\.ini$"
    r"|tests/(__init__|conftest|areas|write_admission_tracker|lock_order_tracker|lock_order_register)\.py$"
    r"|tests/support/"
    r"|apps/(core/lock_order|accounts/(rbac|models)|makerspaces/(models|guards|platform|servability|module_registry)"
    r"|admin_api/permissions|audit/services|tenant_migration/gate_|tenant_rls/|separability/))"
    r"|scripts/(dev\.sh$|affected_(tests|web)\.py$|minio-public-policy\.sh$|ci/(plan_tests\.py|test_parts\.py"
    r"|tests_result\.py|always_run\.txt)$)"
    r"|\.github/(workflows/tests\.yml$|actions/test-image/))"
)
DOCS = re.compile(r"^(docs/|handover/|LICENSE)|\.md$")
# File names too common to mean one file: a test must spell their path.
NOT_TESTED = re.compile(r"^frontend/(e2e/|playwright\.config\.ts$)")  # Playwright runs locally only
WEB_SOURCE = re.compile(r"^frontend/(src/.*\.(ts|tsx|css|json|po|md)|scripts/.*\.test\.ts)$")
COMMON_NAMES = {"__init__.py", "index.ts", "index.tsx", "types.ts", "api.ts", "README.md", "package.json",
                "models.py", "urls.py", "views.py", "conftest.py", "services.py", "helpers.py"}
WEB_SHARED = re.compile(
    r"^frontend/(package(-lock)?\.json$|vite\.config\.ts$|vitest[^/]*\.config\.ts$|tsconfig[^/]*\.json$"
    r"|postcss\.config\.js$|tailwind\.config\.ts$|lingui\.config\.ts$|src/test/setup\.ts$"
    r"|scripts/[^/]*(plugin|pwa|preload|catalogues|builtins|manifest|snapshot)[^/]*\.ts$)"
)
WEB_GUARD = re.compile(r"readdirSync|import\.meta\.glob")


def web_tests(root: Path) -> list[tuple[str, str, str]]:
    """(path, name, text) of every vitest file."""
    return [(p.relative_to(root).as_posix(), p.name, p.read_text(encoding="utf-8", errors="ignore"))
            for folder in ("src", "scripts") for p in (root / folder).rglob("*.test.ts*")]


def web_names(changed: str, text: str) -> bool:
    """Does a web test read this file: by path, by name, or through its backend folder?"""
    base = changed.rsplit("/", 1)[-1]
    if changed in text:
        return True
    if changed.endswith(".py"):
        return False
    folder = changed.rpartition("/")[0]
    return (base not in COMMON_NAMES and base in text) or (
        folder.startswith("backend/") and re.search(re.escape(folder) + "[\"'`]", text) is not None)


def frontend(changed: list[str], root: Path = REPO / "frontend") -> list[str]:
    """``vitest related`` follows importers itself; add the tests it cannot reach through imports."""
    if any(WEB_SHARED.match(f) or SHARED.match(f) and f.startswith(("scripts/ci/", ".github/")) for f in changed):
        return ["ALL"]
    # A deleted or renamed source leaves no import graph to say who depended on it.
    if any(f.startswith("frontend/src/") and WEB_SOURCE.match(f) and ".test." not in f
           and not (root / f[len("frontend/"):]).is_file() for f in changed):
        return ["ALL"]
    # A picture or font has no import graph that vitest follows; tests read those folders.
    if any(f.startswith("frontend/src/") and not WEB_SOURCE.match(f) for f in changed):
        return ["ALL"]
    inputs = {f[len("frontend/"):] for f in changed
              if WEB_SOURCE.match(f) and (root / f[len("frontend/"):]).is_file()}
    # Everything else may be read by a web test: backend fixtures, documentation, deploy files.
    outside = [f for f in changed if not f.startswith("frontend/src/") and not NOT_TESTED.match(f)]
    if not inputs and not outside:
        return []
    docs = any(DOCS.search(f) for f in outside)
    for rel, name, text in web_tests(root):
        if (any(web_names(f, text) for f in outside) or docs and rel.startswith("src/features/docs/")
                or inputs and (".guard." in name or WEB_GUARD.search(text))):
            inputs.add(rel)
    return sorted(inputs)
