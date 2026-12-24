"""Commands in the runbooks and the contribution recipes exist (aud-docs-dev F8, F9)."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
RUNBOOKS = sorted((ROOT / "docs/runbooks").glob("*.md"))
INCIDENTS = [p for p in RUNBOOKS if p.name != "README.md"]
GUIDE = ROOT / "docs/project/contributing.md"


def code(text):
    return "\n".join(re.findall(r"```(?:bash|sh)?\n(.*?)```", text, re.S)) + "\n" + "\n".join(re.findall(r"`([^`\n]+)`", text))


@pytest.mark.parametrize("page", [*RUNBOOKS, GUIDE], ids=lambda p: p.stem)
def test_commands_exist(page):
    commands = {p.stem for p in (ROOT / "backend/apps").glob("*/management/commands/*.py")} | {"makemigrations", "migrate", "seed_demo", "runserver", "spectacular"}
    text = code(page.read_text(encoding="utf-8"))
    assert [c for c in re.findall(r"manage\.py ([a-z_]+)", text) if c not in commands] == []
    assert [s for s in re.findall(r"scripts/[\w./-]+\.(?:sh|py)", text) if not (ROOT / s).is_file()] == []
    services = set(re.findall(r"^  ([a-z-]+):$", (ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8"), re.M))
    for service in re.findall(r"spaceworks-compose\.sh bundled exec (\S+)", text):
        assert service in services


@pytest.mark.parametrize("page", INCIDENTS, ids=lambda p: p.stem)
def test_every_runbook_has_the_same_shape(page):
    text = page.read_text(encoding="utf-8")
    assert "**You see:**" in text
    assert re.findall(r"^## (.+)$", text, re.M) == ["First safe check", "What to do", "Confirm it worked", "Get help when"]
    assert f"]({page.name})" in (ROOT / "docs/runbooks/README.md").read_text(encoding="utf-8")


def test_every_platform_alert_has_a_runbook():
    from apps.integrations.notification_catalog_operations import PLATFORM_EVENTS

    index = (ROOT / "docs/runbooks/README.md").read_text(encoding="utf-8")
    assert [event for event in PLATFORM_EVENTS if f"| `{event}` |" not in index] == []
    assert "runbooks/README.md" in (ROOT / "docs/operator-manual.md").read_text(encoding="utf-8")


def test_every_recipe_names_real_files_and_ends_with_its_proof():
    recipes = GUIDE.read_text(encoding="utf-8").split("## Recipes\n", 1)[1].split("\n## ", 1)[0].split("\n### ")[1:]
    assert len(recipes) >= 4
    for recipe in recipes:
        assert "Prove it: `./scripts/dev.sh" in recipe.rstrip().rsplit("\n", 1)[-1], recipe.splitlines()[0]
        for path in re.findall(r"`((?:backend|frontend|docs)/[\w./-]+)`", recipe):
            assert (ROOT / path).exists(), path
        for path in re.findall(r"\btests/[\w./]+", recipe):
            assert (ROOT / "backend" / path).exists() or (ROOT / path).exists(), path
