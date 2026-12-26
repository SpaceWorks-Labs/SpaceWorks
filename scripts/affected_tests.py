#!/usr/bin/env python3
"""Print the tests affected by the changes since AFFECTED_BASE, one per line.

Used by ``scripts/dev.sh affected``, ``.githooks/pre-push`` and the quick run of the Tests workflow
(``scripts/ci/plan_tests.py``, decision 2385). The base defaults to the upstream branch (else the
previous commit); uncommitted and untracked changes count too.

  affected_tests.py backend   pytest paths relative to backend/, or the single word ALL
                              when shared code or the test setup itself changed
  affected_tests.py frontend  inputs for ``vitest related``, relative to frontend/, or ALL

Backend selection, over the committed test tree:
  * a changed module, plus the modules that import it (one level of dependents); a change to an
    app's models, migrations, apps.py, views, urls, serializers or permissions widens to the app;
    a test is selected when it, or a test helper it imports, imports one of those;
  * tests that reach a changed app by URL only (they never import it) are selected through the
    test paths that ``backend/tests/areas.py`` gives the app's areas;
  * a changed test file, test helper, conftest or test data file selects every test that uses it;
  * any other file (deploy, scripts, web, docs) selects the tests that name it;
  * migration-rewind files run only when a migration or their own test code changed;
  * the two slow census files are left to the full run;
  * a change of documentation only selects the documentation guards and the tests that name it.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from fnmatch import fnmatchcase, translate
from functools import lru_cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from tests import areas  # noqa: E402  (static ownership, no Django setup)

# Code that nearly everything runs through, and the test setup itself: only the full run is honest.
SHARED = re.compile(
    r"^(backend/(config/|requirements[^/]*\.txt$|Dockerfile$|conftest\.py$|manage\.py$|pytest\.ini$"
    r"|tests/(__init__|conftest|areas|write_admission_tracker|lock_order_tracker|lock_order_register)\.py$"
    r"|tests/support/"
    r"|apps/(core/lock_order|accounts/(rbac|models)|makerspaces/(models|guards|platform|servability|module_registry)"
    r"|admin_api/permissions|audit/services|tenant_migration/gate_|tenant_rls/|separability/))"
    r"|scripts/(dev\.sh$|affected_tests\.py$|minio-public-policy\.sh$|ci/(plan_tests\.py|test_parts\.py"
    r"|tests_result\.py|always_run\.txt)$)"
    r"|\.github/(workflows/tests\.yml$|actions/test-image/))"
)
APP_WIDE = re.compile(r"^(models|migrations|apps|views|urls|serializers|permissions|admin)(\.py$|/)")
IMPORT = re.compile(r"^\s*(?:from\s+(apps(?:\.\w+)*)\s+import\s+([^#\n]+)|import\s+(apps(?:\.\w+)+))", re.M)
DOCS = re.compile(r"^(docs/|handover/|LICENSE)|\.md$")
DOC_GUARDS = ("tests/docs/test_*.py", "tests/test_*_doc.py", "tests/test_environment_reference_drift.py")
HEAVY = ("tests/census/test_role_matrix_census_D07.py", "tests/census/test_factory_census_D02.py")
REWIND_MARK = "MigrationExecutor"
# File names too common to mean one file: a test must spell their path.
COMMON_NAMES = {"__init__.py", "index.ts", "index.tsx", "types.ts", "api.ts", "README.md", "package.json",
                "models.py", "urls.py", "views.py", "conftest.py", "services.py", "helpers.py"}
WEB_SHARED = re.compile(
    r"^frontend/(package(-lock)?\.json$|vite\.config\.ts$|vitest[^/]*\.config\.ts$|tsconfig[^/]*\.json$"
    r"|postcss\.config\.js$|tailwind\.config\.ts$|lingui\.config\.ts$|src/test/setup\.ts$"
    r"|scripts/[^/]*(plugin|pwa|preload|catalogues|builtins|manifest|snapshot)[^/]*\.ts$)"
)
WEB_GUARD = re.compile(r"readdirSync|import\.meta\.glob")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def changed_files() -> list[str]:
    # Default base: the upstream branch if there is one (what is not pushed yet), else the
    # previous commit. Never a long-lived branch like origin/dev, which can be hundreds of
    # commits behind a release branch and would select everything.
    base = os.environ.get("AFFECTED_BASE")
    if not base:
        try:
            base = git("rev-parse", "--verify", "--quiet", "@{upstream}").strip()
        except subprocess.CalledProcessError:
            base = "HEAD~1"
    # --no-renames: a moved module must select by its old name too.
    files = set(git("diff", "--name-only", "--no-renames", base, "--").split("\n"))
    files |= set(git("ls-files", "--others", "--exclude-standard").split("\n"))
    return sorted(files - {""})


def imports(path: Path) -> set[str]:
    """Every ``apps...`` module and imported name a file references, as dotted paths."""
    found: set[str] = set()
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return found
    for module, names, plain in IMPORT.findall(text):
        if plain:
            found.add(plain)
            continue
        found.add(module)
        for name in names.replace("(", " ").replace(")", " ").replace("\\", " ").split(","):
            name = name.strip().split(" as ")[0].strip()
            if name.isidentifier():
                found.add(f"{module}.{name}")
    return found


def touches(refs: set[str], targets: set[str]) -> bool:
    """A ref is a target or lies inside one."""
    for ref in refs:
        while ref:
            if ref in targets:
                return True
            ref = ref.rpartition(".")[0]
    return False


@lru_cache(maxsize=None)
def is_file(path: Path) -> bool:
    return path.is_file()


@lru_cache(maxsize=None)
def rewinds_migrations(path: Path) -> bool:
    return REWIND_MARK in path.read_text(encoding="utf-8-sig")


def module_of(rel: str) -> str:
    """backend/apps/events/services/x.py -> apps.events.services.x"""
    mod = rel[len("backend/"):-len(".py")].replace("/", ".")
    return mod[: -len(".__init__")] if mod.endswith(".__init__") else mod


class Test:
    """What one test file uses, read from source: itself, its helpers and the conftests above it."""

    def __init__(self, root: Path, path: Path):
        self.rel = path.relative_to(root).as_posix()
        self.modules: set[str] = {module_of("backend/" + self.rel)}
        self.strings: set[str] = set()
        self.refs: set[str] = set()  # apps.*: from the test and its helpers, not from conftests
        self.rewind = False
        conftests = [p / "conftest.py" for p in path.parents if root / "tests" in p.parents]
        pending = [(path, True)] + [(p, False) for p in conftests if is_file(p)]
        seen = set()
        while pending:
            current, own = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            modules, strings = areas._references(current)
            modules = set(modules) | {m for s in strings for m in re.findall(r"\b(?:apps|tests|scripts)(?:\.\w+)+", s)}
            self.modules |= modules | {module_of("backend/" + current.relative_to(root).as_posix())}
            self.strings |= strings
            if own:
                self.refs |= {m for m in modules if m.split(".")[0] == "apps"}
                self.rewind |= current == path and rewinds_migrations(current)
            for module in modules:
                if module.startswith("tests."):
                    helper = root.joinpath(*module.split(".")).with_suffix(".py")
                    if is_file(helper) and helper.name != "conftest.py":
                        pending.append((helper, own))
        self.text = "\n".join(self.strings)

    def names(self, changed: str) -> bool:
        base = changed.rsplit("/", 1)[-1]
        return changed in self.text or (base not in COMMON_NAMES and base in self.strings)


@lru_cache(maxsize=None)
def test_tree(root: Path) -> list[Test]:
    return [Test(root, p) for p in sorted((root / "tests").rglob("test_*.py")) if "__pycache__" not in p.parts]


def _app_selection(root: Path, changed: list[str], tests: list[Test]) -> set[str]:
    targets: set[str] = set()
    apps: set[str] = set()
    for f in changed:
        if not f.startswith("backend/apps/"):
            continue
        app, _, inner = f[len("backend/apps/"):].partition("/")
        apps.add(app)
        if inner and (APP_WIDE.match(inner) or not f.endswith(".py")):
            targets.add(f"apps.{app}")
        elif f.endswith(".py"):
            targets.add(module_of(f))
    if not targets:
        return set()
    wanted = set(targets)
    for source in (root / "apps").rglob("*.py"):
        if touches(imports(source), targets):
            wanted.add(module_of("backend/" + source.relative_to(root).as_posix()))
    chosen = {t.rel for t in tests if touches(t.refs, wanted)}
    for app in apps:  # reached by URL only: by the path ownership of the app's areas
        globs = [translate(g) for name in areas.owners_for_app(app) for g in areas.AREAS[name].paths]
        if globs:
            owned = re.compile("|".join(globs))
            chosen |= {t.rel for t in tests if owned.match(t.rel) and not touches(t.refs, {f"apps.{app}"})}
    return chosen


def backend_selection(changed: list[str], root: Path | None = None) -> dict | None:
    """None: run everything. Else the main tests, migration rewinds, tombstone tests and what was left out."""
    if any(SHARED.match(f) for f in changed):
        return None
    root = root or areas.BACKEND
    docs_only = bool(changed) and all(DOCS.search(f) for f in changed)
    tests = test_tree(root)
    chosen = set() if docs_only else _app_selection(root, changed, tests)
    own: set[str] = set()  # selected because their own test code changed
    if any(DOCS.search(f) for f in changed):
        chosen |= {t.rel for t in tests if any(fnmatchcase(t.rel, g) for g in DOC_GUARDS)}
    for f in changed:
        if f.startswith("backend/tests/"):
            inner = f[len("backend/"):]
            if f.endswith("/conftest.py"):
                folder = inner.rsplit("/", 1)[0] + "/"
                hit = {t.rel for t in tests if t.rel.startswith(folder) or touches(t.modules, {module_of(f)})}
            elif f.endswith(".py"):
                hit = {t.rel for t in tests if touches(t.modules, {module_of(f)})}
            else:  # test data: whoever names it, else its whole folder
                folder = inner.rsplit("/", 1)[0] + "/"
                hit = ({t.rel for t in tests if t.names(f.rsplit("/", 1)[-1])}
                       or {t.rel for t in tests if t.rel.startswith(folder)})
            own |= hit
        elif not f.startswith("backend/apps/"):
            module = module_of(f) if f.startswith("backend/") and f.endswith(".py") else None
            chosen |= {t.rel for t in tests if t.names(f) or (module and touches(t.modules, {module}))}
    chosen |= own
    migrations = any(re.match(r"^backend/apps/[^/]+/migrations/", f) for f in changed)
    rewind = {t.rel for t in tests if t.rewind}
    rewinds = rewind if migrations else rewind & own
    heavy = sorted(set(HEAVY) & chosen)
    tombstone = sorted(r for r in chosen if r.startswith("tests/tombstone/"))
    main = sorted(chosen - rewind - set(HEAVY) - set(tombstone))
    return {"tests": main, "rewinds": sorted(rewinds), "tombstone": tombstone,
            "heavy_skipped": heavy, "docs_only": docs_only}


def backend(changed: list[str]) -> list[str]:
    selected = backend_selection(changed)
    if selected is None:
        return ["ALL"]
    if selected["heavy_skipped"]:
        print(f"Left to the full run: {', '.join(selected['heavy_skipped'])}", file=sys.stderr)
    return sorted(selected["tests"] + selected["rewinds"])


def frontend(changed: list[str], root: Path = REPO / "frontend") -> list[str]:
    """``vitest related`` follows importers itself; add the tests it cannot reach through imports."""
    if any(WEB_SHARED.match(f) or SHARED.match(f) and f.startswith(("scripts/ci/", ".github/")) for f in changed):
        return ["ALL"]
    inputs = {f[len("frontend/"):] for f in changed
              if re.match(r"^frontend/(src/.*\.(ts|tsx|css|json|po)|scripts/.*\.test\.ts)$", f)
              and (root / f[len("frontend/"):]).is_file()}
    outside = [f for f in changed if not f.startswith(("frontend/src/", "backend/apps/", "backend/tests/"))]
    if not inputs and not outside:
        return []
    web_tests = [p for folder in ("src", "scripts") for p in (root / folder).rglob("*.test.ts*")]
    named = {name for f in outside for name in [f.rsplit("/", 1)[-1]] if name not in COMMON_NAMES}
    docs = any(DOCS.search(f) for f in outside)
    for path in web_tests:
        rel = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8", errors="ignore")
        if (any(name in text for name in named) or docs and rel.startswith("src/features/docs/")
                or inputs and (".guard." in path.name or WEB_GUARD.search(text))):
            inputs.add(rel)
    return sorted(inputs)


def main() -> int:
    scope = sys.argv[1] if len(sys.argv) > 1 else ""
    if scope not in ("backend", "frontend"):
        print("usage: affected_tests.py backend|frontend", file=sys.stderr)
        return 2
    os.chdir(git("rev-parse", "--show-toplevel").strip())
    changed = changed_files()
    sys.stdout.reconfigure(newline="\n")  # bash reads this with mapfile; no CR on Windows
    print("\n".join(backend(changed) if scope == "backend" else frontend(changed)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
