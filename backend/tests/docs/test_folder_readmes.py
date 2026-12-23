"""Every backend app and frontend feature explains itself in a README that matches its code (aud-docs-dev F1, F2)."""
import re
from functools import lru_cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
APPS = ROOT / "backend/apps"
FEATURES = ROOT / "frontend/src/features"
APP_HEADINGS = ["Owns", "Main models", "API routes and permission actions", "Background tasks and schedules",
                "Signals sent and received", "Settings, module and capability keys", "Constants", "Calls",
                "Called by", "When its module is off", "Tests"]
FEATURE_HEADINGS = ["Screens", "Routes", "API and query keys", "Who can see it"]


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


@pytest.mark.parametrize("app", app_folders())
def test_app_readme(app):
    assert problems(APPS / app, APP_HEADINGS) == []
    text = (APPS / app / "README.md").read_text(encoding="utf-8")
    prose = re.sub(r"```.*?```", "", text, flags=re.S)
    unknown = [name for name in re.findall(r"`([^`\n]+)`", prose)
               if any(part not in backend_words() for part in re.findall(r"[A-Za-z_][\w-]*", name))]
    assert unknown == [], f"{app}/README.md names things the code does not have"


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


def test_a_new_folder_without_a_readme_is_refused(tmp_path):
    assert problems(tmp_path, APP_HEADINGS) == ["no README.md"]
    (tmp_path / "README.md").write_text("# x\n\n## Owns\n", encoding="utf-8")
    assert problems(tmp_path, APP_HEADINGS) == ["headings are ['Owns']"]
