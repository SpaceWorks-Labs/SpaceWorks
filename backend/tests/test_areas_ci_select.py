"""The affected-test selector (scripts/affected_tests.py, decision 2385) on a small made-up backend."""
import sys

import pytest

from tests import areas

sys.path.insert(0, str(areas.ROOT / "scripts"))

import affected_tests as selector  # noqa: E402

TREE = {
    "apps/events/services.py": "X = 1\n",
    "apps/events/caller.py": "from apps.events.services import X\n",
    "apps/events/views.py": "X = 1\n",
    "apps/shop/models.py": "X = 1\n",
    "tests/events/helpers.py": "from apps.events.services import X\n",
    "tests/events/data.json": "{}\n",
    "tests/events/conftest.py": "import pytest\n",
    "tests/events/test_direct.py": "from apps.events.caller import X\n",
    "tests/events/test_by_url.py": "URL = '/api/v1/events/'\n",
    "tests/events/test_reads_data.py": "NAME = 'data.json'\n",
    "tests/events/test_helped.py": "from .helpers import X\n",
    "tests/shop/test_shop.py": "from apps.shop.models import X\n",
    "tests/shop/test_uses_events_helper.py": "from tests.events import helpers\n",
    "tests/shop/test_rewind.py": "from django.db.migrations.executor import MigrationExecutor\n",
    "tests/shop/test_files.py": "PATH = 'deploy/Caddyfile'\n",
    "tests/docs/test_pages.py": "def test_x(): pass\n",
    "tests/census/test_factory_census_D02.py": "from apps.shop.models import X\n",
    "tests/tombstone/test_gone.py": "from apps.shop.models import X\n",
    "tests/i18n/test_catalogue.py": "def test_x(): pass\n",
    "tests/test_readme_folders.py": "FOLDERS = ('frontend', 'src')\n",
    "tests/test_admin_pages.py": "def test_x(): pass\n",
}
URL_AND_DIRECT = ["tests/events/test_by_url.py", "tests/events/test_reads_data.py"]


@pytest.fixture
def backend(tmp_path, monkeypatch):
    for name, source in TREE.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    monkeypatch.setattr(areas, "BACKEND", tmp_path)
    areas._references.cache_clear()
    yield tmp_path
    areas._references.cache_clear()


def select(backend, *changed):
    return selector.backend_selection(list(changed), backend)


def test_one_app_changed_selects_importers_helpers_users_and_url_only_tests(backend):
    chosen = select(backend, "backend/apps/events/services.py")["tests"]
    assert chosen == sorted(URL_AND_DIRECT + [
        "tests/events/test_direct.py", "tests/events/test_helped.py", "tests/shop/test_uses_events_helper.py"])


def test_a_changed_test_helper_selects_every_test_that_imports_it(backend):
    chosen = select(backend, "backend/tests/events/helpers.py")
    assert chosen["tests"] == ["tests/events/test_helped.py", "tests/shop/test_uses_events_helper.py"]


def test_changed_test_files_conftest_and_data(backend):
    assert select(backend, "backend/tests/shop/test_shop.py")["tests"] == ["tests/shop/test_shop.py"]
    under = select(backend, "backend/tests/events/conftest.py")["tests"]
    assert under == sorted(n for n in TREE if n.startswith("tests/events/test_"))
    assert select(backend, "backend/tests/events/data.json")["tests"] == ["tests/events/test_reads_data.py"]


def test_rewinds_run_only_for_a_migration_or_their_own_file(backend):
    assert select(backend, "backend/apps/shop/models.py")["rewinds"] == []
    assert select(backend, "backend/apps/shop/migrations/0002_x.py")["rewinds"] == ["tests/shop/test_rewind.py"]
    assert select(backend, "backend/tests/shop/test_rewind.py")["rewinds"] == ["tests/shop/test_rewind.py"]


def test_the_heavy_census_and_the_tombstone_tests_are_kept_apart(backend):
    chosen = select(backend, "backend/apps/shop/models.py")
    assert chosen["heavy_skipped"] == ["tests/census/test_factory_census_D02.py"]
    assert chosen["tombstone"] == ["tests/tombstone/test_gone.py"]
    assert not [f for f in chosen["tests"] if "tombstone" in f or "factory_census" in f]


def test_documentation_only_runs_the_documentation_guards(backend):
    chosen = select(backend, "docs/anything.md", "README.md")
    assert chosen["docs_only"] and chosen["tests"] == ["tests/docs/test_pages.py"]


def test_another_file_selects_the_tests_that_name_it(backend):
    assert select(backend, "deploy/Caddyfile")["tests"] == ["tests/shop/test_files.py"]


def test_a_web_change_runs_the_backend_guards_that_read_the_web_tree(backend):
    assert select(backend, "frontend/src/features/x/Screen.tsx")["tests"] == ["tests/test_readme_folders.py"]


def test_translations_and_templates_select_their_tests(backend):
    assert select(backend, "backend/locale/de/LC_MESSAGES/django.po")["tests"] == ["tests/i18n/test_catalogue.py"]
    assert select(backend, "backend/templates/admin/accounts/x.html")["tests"] == [
        "tests/i18n/test_catalogue.py", "tests/test_admin_pages.py"]


@pytest.mark.parametrize("path", ["something.new", ".github/workflows/checks.yml", "backend/newthing/x.py",
                                  "backend/apps/brandnew/engine.py"])
def test_a_file_no_rule_knows_means_the_full_run(backend, path):
    assert select(backend, path) is None


@pytest.mark.parametrize("path", ["frontend/e2e/a.spec.ts", "backend/tests/docs/documentation.test.cjs",
                                  "backend/tests/events/test_deleted.py"])
def test_files_with_nothing_to_run_here_do_not_force_the_full_run(backend, path):
    assert select(backend, path) is not None


def test_no_change_selects_nothing(backend):
    assert select(backend)["tests"] == []


@pytest.mark.parametrize("path", [
    "backend/config/settings.py", "backend/requirements.txt", "backend/Dockerfile", "backend/conftest.py",
    "backend/tests/conftest.py", "backend/tests/areas.py", "backend/apps/accounts/rbac_actions.py",
    "backend/apps/core/lock_order.py", "backend/apps/makerspaces/guards.py", "scripts/dev.sh",
    "scripts/affected_tests.py", "scripts/affected_web.py", "scripts/ci/always_run.txt", ".github/workflows/tests.yml",
    ".github/actions/test-image/action.yml",
])
def test_shared_code_and_the_test_setup_mean_the_full_run(path):
    assert selector.backend_selection([path]) is None


@pytest.mark.parametrize("changed,expected", [
    (["frontend/package.json"], ["ALL"]),
    (["frontend/vite.config.ts"], ["ALL"]),
    (["frontend/src/test/setup.ts"], ["ALL"]),
    (["frontend/src/assets/illustrations/box.svg"], ["ALL"]),
    (["backend/apps/events/services.py"], []),
])
def test_web_inputs_for_shared_config_and_backend_only_changes(changed, expected):
    assert selector.frontend(changed) == expected


def test_a_backend_fixture_selects_the_web_tests_that_read_it_or_its_folder(tmp_path):
    for name, source in {"src/a.test.ts": "read('../backend/apps/cards/fixtures/curve.json')",
                         "src/b.test.ts": 'resolve(here, "../backend/apps/cards/fixtures")',
                         "src/c.test.ts": "nothing"}.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(source, encoding="utf-8")
    assert selector.frontend(["backend/apps/cards/fixtures/curve.json"], tmp_path) == ["src/a.test.ts", "src/b.test.ts"]
    assert selector.frontend(["backend/apps/cards/fixtures/new.json"], tmp_path) == ["src/b.test.ts"]


def test_web_inputs_add_the_whole_tree_guards_to_changed_sources(tmp_path):
    for name, source in {"src/a.ts": "", "src/a.test.ts": "", "src/x.guard.test.ts": "",
                         "src/tree.test.ts": "readdirSync(dir)", "src/other.test.ts": ""}.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(source, encoding="utf-8")
    assert selector.frontend(["frontend/src/a.ts", "frontend/src/gone.test.ts"], tmp_path) == [
        "src/a.ts", "src/tree.test.ts", "src/x.guard.test.ts"]
    # Who imported a deleted source cannot be known any more: the whole web suite.
    assert selector.frontend(["frontend/src/a.ts", "frontend/src/gone.ts"], tmp_path) == ["ALL"]
