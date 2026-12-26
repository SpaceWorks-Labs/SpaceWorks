"""Every backend app and frontend feature explains itself in a README that matches its code (aud-docs-dev F1, F2; r2 F1, F2)."""
import re
from importlib import import_module
from functools import lru_cache
from pathlib import Path

import pytest

from . import route_facts

ROOT = Path(__file__).resolve().parents[3]
APPS = ROOT / "backend/apps"
FEATURES = ROOT / "frontend/src/features"
APP_HEADINGS = ["Owns", "Main models", "API routes and permission actions", "Background tasks and schedules",
                "Signals sent and received", "Settings, module and capability keys", "Constants", "Calls",
                "Called by", "When its module is off", "Tests"]
FEATURE_HEADINGS = ["Screens", "Routes", "API and query keys", "Who can see it"]


ROW = re.compile(r"^\| `(/[^`]+)` \| (\d+) \| (.*) \|$", re.M)
DECIDED = "decided in the view, by space, record or role: see ["
# Read by hand in the code (r4 F1), so the reader is not its own judge. Update a line only after reading the view.
FACTS = {
    # r4: the view picks the scope, action or person, so no single permission may be named.
    ("analytics", "/api/v1/admin/makerspaces/{makerspace_id}/grafana"): DECIDED,
    ("analytics", "/api/v1/admin/makerspaces/{makerspace_id}/metabase"): DECIDED,
    ("analytics", "/api/v1/admin/makerspaces/{makerspace_id}/telemetry"): DECIDED,
    ("operations", "/api/v1/admin/makerspaces/{makerspace_id}/saved-report-views"): DECIDED,
    ("operations", "/api/v1/admin/makerspace/{makerspace_id}/analytics"): DECIDED,
    ("event_reimbursements", "/api/v1/admin/events/{pk}/reimbursements"): DECIDED,
    ("admin_api", "/api/v1/admin/machine-service/requests"): DECIDED,
    # Always the same literal check.
    ("warranty", "/api/v1/admin/assets/{pk}/warranty"): "staff with `EDIT_INVENTORY`",
    ("audit", "/api/v1/admin/makerspace/{makerspace_id}/audit-verifications"): "staff with `VIEW_AUDIT`",
    ("data_export", "/api/v1/admin/makerspace/{makerspace_id}/data-exports"): "staff with `MANAGE_MAKERSPACE`",
    ("evidence", "/api/v1/admin/makerspaces/{makerspace_id}/evidence-retention"): "staff with `MANAGE_MAKERSPACE`",
    ("machines", "/api/v1/admin/makerspace/{makerspace_id}/machine-service-report"): "staff with `MANAGE_MACHINES`",
    ("managed_hosting", "/api/v1/admin/makerspace/{makerspace_id}/hosting-invoices"): "staff with `MANAGE_MAKERSPACE`",
    ("notifications", "/api/v1/notifications/broadcasts/{makerspace_id}"): "staff with `MANAGE_MEMBERS`",
    ("backup", "/api/v1/admin/makerspace/{makerspace_id}/backup-status"): "staff with `MANAGE_MAKERSPACE`",
    ("tenant_migration", "/api/v1/admin/makerspace/{makerspace_id}/selfhost-move-request"):
        "staff with `MANAGE_MAKERSPACE`",
    ("integrations", "/api/v1/admin/makerspace/{makerspace_id}/chat-templates"): "staff with `MANAGE_MAKERSPACE`",
    # A public callback beside a Space Manager's button.
    ("integrations", "/api/v1/integrations/makerspace/{makerspace_id}/slack"): "decided in the view, by space, record or role: see [",
}


def app_folders():
    return sorted(p.name for p in APPS.iterdir() if (p / "__init__.py").is_file())


def feature_folders():
    return sorted(p.name for p in FEATURES.iterdir()
                  if p.is_dir() and any(p.rglob("*.ts*")))


def problems(folder, headings):
    readme = folder / "README.md"
    if not readme.is_file():
        return ["no README.md"]
    found = re.findall(r"^## (.+)$", readme.read_text(encoding="utf-8"), re.M)
    return [] if found[:len(headings)] == headings else [f"headings are {found}"]


@lru_cache
def backend_words():
    words = set()
    for root in (APPS, ROOT / "backend/config", ROOT / "backend/tests"):
        for path in root.rglob("*.py"):
            words.add(path.stem)
            words.update(path.relative_to(ROOT / "backend").parts)
            words.update(re.findall(r"[\w-]+", path.read_text(encoding="utf-8")))
    return words


all_routes = lru_cache(route_facts.routes)


def section(text, heading):
    found = re.search(rf"^## {heading}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return found[1] if found else ""


def route_problems(app, text):
    """Rows that name no mounted route, too many routes, or anything but what the reader finds in the views."""
    wrong = []
    rows = route_facts.group({p: v for p, v in all_routes().items() if v.__module__.startswith(f"apps.{app}.")})
    for prefix, count, who in ROW.findall(text):
        paths = rows.get(prefix) or [p for p in all_routes() if p.rstrip("/") == prefix]
        if not paths or len(paths) < int(count):
            wrong.append(f"{prefix}: {len(paths)} routes, not {count}")
        elif who != (right := route_facts.cell(app, paths, all_routes())):
            wrong.append(f"{prefix}: write `{right}`, not `{who}`")
    return wrong


def task_problems(app, text):
    """Both directions: a task the schedule does not have, and a scheduled task the table leaves out."""
    from django.conf import settings

    part = section(text, "Background tasks and schedules")
    scheduled = {entry["task"].rsplit(".", 1)[1] for entry in settings.CELERY_BEAT_SCHEDULE.values()
                 if entry["task"].startswith(f"apps.{app}.")}
    listed = set(re.findall(r"^\| `(\w+)` \|", part, re.M))
    known = {name.rsplit(".", 1)[1] for name in route_facts.registered_tasks() if name.startswith(f"apps.{app}.")}
    demand = re.search(r"^Started on demand by the app: (.+?)\n\n", part, re.M | re.S)
    return sorted(listed ^ scheduled) + sorted(set(re.findall(r"`(\w+)`", demand[1] if demand else "")) - known)


def entry_point_problems(app, text):
    found = re.search(r"^Entry points for other apps: (.+?)\n\n", text, re.M | re.S)
    missing = []
    for name in re.findall(r"`([^`]+)`", found[1] if found else ""):
        module, _, attribute = name.rpartition(".")
        try:
            if module:
                assert hasattr(import_module(f"apps.{app}.{module}"), attribute)
        except (ImportError, AssertionError):
            missing.append(name)
    return missing


def screen_problems(folder, text):
    names = re.findall(r"`([^`]+)`", section(text, "Screens"))
    source = "\n".join(p.read_text(encoding="utf-8") for p in folder.rglob("*.tsx") if ".test." not in p.name)
    return [name for name in names if not re.match(r"[A-Z]", name)
            or not re.search(rf"^export (?:default )?(?:function|const|class) {name}\b", source, re.M)]


@lru_cache
def route_sources():
    files = [ROOT / "frontend/src/AppRoutes.tsx", ROOT / "frontend/src/kioskRoutes.tsx",
             *(p for p in FEATURES.rglob("*Routes.tsx"))]
    return "\n".join(p.read_text(encoding="utf-8") for p in files)


def screen_route_problems(text):
    """A listed address must be a route path in the route files, beside a component they use."""
    wrong = []
    for path, rest in re.findall(r"^- `(/[^`]*)`: (.+)$", section(text, "Routes"), re.M):
        quoted = [f'"{path}"', f'"{path[1:]}"', f'"/m/:slug{path}"']
        if not any(f"path={q}" in route_sources() for q in quoted):
            wrong.append(path)
        wrong += [name for name in re.findall(r"`(\w+)`", rest) if name not in route_sources()]
    return wrong


@pytest.mark.parametrize("app", app_folders())
def test_app_readme(app):
    assert problems(APPS / app, APP_HEADINGS) == []
    text = (APPS / app / "README.md").read_text(encoding="utf-8")
    prose = re.sub(r"```.*?```", "", text, flags=re.S)
    unknown = [name for name in re.findall(r"`([^`\n]+)`", prose)
               if any(part not in backend_words() for part in re.findall(r"[A-Za-z_][\w-]*", name))]
    assert unknown == [], f"{app}/README.md names things the code does not have"
    assert route_problems(app, text) == []
    assert " ".join(text.split()).count('"Public" means no sign-in') <= 1
    assert task_problems(app, text) == []
    assert entry_point_problems(app, text) == []


@pytest.mark.parametrize("feature", feature_folders())
def test_feature_readme(feature):
    folder = FEATURES / feature
    assert problems(folder, FEATURE_HEADINGS) == []
    text = (folder / "README.md").read_text(encoding="utf-8")
    source = "\n".join(p.read_text(encoding="utf-8") for p in folder.rglob("*.ts*"))
    keys = [key for block in re.findall(r"^- (?:`queryKey` roots|Invalidates): (.+?)(?=\n- |\n\n)", text, re.M | re.S)
            for key in re.findall(r"`([^`]+)`", block)]
    assert [key for key in keys if f'"{key}"' not in source] == []
    modules = re.search(r"^- API modules: (.+?)(?=\n- |\n\n)", text, re.M | re.S)
    for name in re.findall(r"`([^`]+)`", modules[1] if modules else ""):
        assert (folder / name).is_file(), f"{feature}/README.md names {name}"
    assert screen_problems(folder, text) == []
    assert screen_route_problems(text) == []


@pytest.mark.parametrize("app,prefix", FACTS)
def test_the_readme_agrees_with_what_was_read_by_hand(app, prefix):
    rows = {path: who for path, _, who in ROW.findall((APPS / app / "README.md").read_text(encoding="utf-8"))}
    want = FACTS[app, prefix]
    assert rows[prefix].startswith(want) if want.endswith("[") else rows[prefix] == want


def test_the_public_tool_routes_say_when_an_account_is_needed():
    text = (APPS / "hardware_requests/README.md").read_text(encoding="utf-8")
    assert "signed-in person; account-less only where the space has no member accounts" in text


def test_every_provider_callback_is_in_a_readme():
    pages = "\n".join((APPS / app / "README.md").read_text(encoding="utf-8") for app in app_folders())
    missing = [path for path in all_routes() if path.startswith("/api/v1/webhooks/")
               and f"`{path.rstrip('/')}`" not in pages]
    assert missing == []


def test_made_up_names_are_refused():
    row = "| `{}` | {} | {} |".format
    tools, exports = "/api/v1/public/{makerspace_slug}/tools", "/api/v1/admin/makerspace/{makerspace_id}/data-exports"
    grafana = "/api/v1/admin/makerspaces/{makerspace_id}/grafana"
    channels = "/api/v1/integrations/makerspace/{makerspace_id}/channels-test"
    assert route_problems("hardware_requests", row(tools, 1, "public"))
    assert route_problems("hardware_requests", row("/api/v1/admin/makerspaces/{makerspace_id}/requests/issue", 1, "staff"))
    assert route_problems("data_export", row(exports, 999, "staff with `MANAGE_MAKERSPACE`"))
    assert route_problems("data_export", row(exports, 1, "staff with `MANAGE_MACHINES`"))
    assert not route_problems("data_export", row(exports, 1, "staff with `MANAGE_MAKERSPACE`"))
    assert route_problems("analytics", row(grafana, 1, "superadmin"))
    assert route_problems("integrations", row(channels, 1, "signed-in person"))
    assert not route_problems("integrations", row(channels, 1, "Space Manager"))
    assert "delete" in task_problems("payments", "## Background tasks and schedules\n\n| `delete` | daily |\n")
    assert entry_point_problems("payments", "Entry points for other apps: `services.refunds`.\n\n") == ["services.refunds"]
    assert screen_problems(FEATURES / "finance", "## Screens\n\n`MadeUpPage`.\n") == ["MadeUpPage"]
    assert screen_route_problems("## Routes\n\n- `/made/up`: `MadeUpPage`\n") == ["/made/up", "MadeUpPage"]


def test_a_new_folder_without_a_readme_is_refused(tmp_path):
    assert problems(tmp_path, APP_HEADINGS) == ["no README.md"]
    (tmp_path / "README.md").write_text("# x\n\n## Owns\n", encoding="utf-8")
    assert problems(tmp_path, APP_HEADINGS) == ["headings are ['Owns']"]
