"""A page may only name a command, script, button or menu entry that exists.

No Django and no database: commands come from the command files, labels from the screens' source.
"""
import re

import pytest

from tests.docs.test_people_docs import DOCS, ROOT, pages, read, section

# History and records of decisions describe what was true then.
HISTORY = ("changelog/", "decisions/", "PROJECT-HISTORY", "frontend-pages/", "upgrade-to-0.11", "release-0.11")
# Django's and axes' own commands the pages use.
BUILT_IN = {"axes_reset_ip", "axes_reset_username", "changepassword", "check", "collectstatic", "compilemessages",
            "makemessages", "makemigrations", "migrate", "shell", "showmigrations", "spectacular", "test"}
# Run inside the development container, not on a server.
DEVELOPER = {"docs/i18n.md"}
WRAPPER = "bash scripts/spaceworks-compose.sh bundled "
ONE_OFF = f"{WRAPPER}run --rm --no-deps backend --role management python manage.py "
# Buttons and menus of other products, and answers of the installer that are not menu entries.
ELSEWHERE = {
    "API-only", "Add Asset", "Add service account token", "Community seat", "Configure → OAuth applications",
    "Email: 1) later", "External S3-compatible buckets", "Full (strict)", "HTTPS option 3",
    "Require approval for all external contributors", "Share -> Share externally", "Tests → Run workflow", "Ubuntu",
    "Zero Trust",
}


def living_pages():
    names = [f"docs/{name}" for name in pages().values() if not name.startswith(HISTORY)]
    return ["README.md", *sorted(names)]


def commands():
    return {path.stem: path for path in (ROOT / "backend" / "apps").rglob("management/commands/*.py")
            if path.stem != "__init__"}


def lines(name):
    """The page's lines, with a shell line split by a backslash joined again."""
    return read(name).replace("\\\n", " ").splitlines()


def test_every_management_command_and_option_exists():
    known, wrong = commands(), []
    for name in living_pages():
        for line in lines(name):
            for command, rest in re.findall(r"manage\.py ([a-z][a-z0-9_]+)([^`|]*)", line):
                if command not in known:
                    wrong += [] if command in BUILT_IN else [f"{name}: {command}"]
                    continue
                source = known[command].read_text(encoding="utf-8")
                wrong += [f"{name}: {command} {option}"
                          for option in re.findall(r"(?<![\w-])--[a-z][a-z-]+", rest) if option not in source]
    assert wrong == [], wrong
    # The write fence takes one scope: argparse refuses the two together.
    assert not [name for name in living_pages() if re.search(r"--global\s+--all-makerspaces", read(name))]


def test_every_script_a_page_names_exists():
    folders = (ROOT, ROOT / "backend", ROOT / "frontend")
    missing = [f"{name}: {script}" for name in living_pages() for script in
               re.findall(r"(?<![\w/.-])(?:\./)?(scripts/[\w./-]+\.(?:sh|py|ps1|mjs|cjs|js))\b", read(name))
               if not any((folder / script).exists() for folder in folders)]
    assert missing == []


def test_no_page_gives_a_command_that_only_runs_inside_the_container():
    # There is no Python app on the host: a management command needs the Compose wrapper in front.
    wrong = []
    for name in set(living_pages()) - DEVELOPER:
        shell = False
        for number, line in enumerate(lines(name), 1):
            if re.match(r"\s*```", line):
                shell = not shell and bool(re.match(r"\s*```(?:bash|sh|shell|console)\b", line))
            elif shell and re.match(r"\s*(?:\$ )?(?:python3? manage\.py|docker compose run)", line):
                wrong.append(f"{name}:{number}")
    assert sorted(wrong) == []


def screen_sources():
    parts = [path.read_text(encoding="utf-8") for path in (ROOT / "frontend" / "src").rglob("*.ts*")
             if ".test." not in path.name and "generated" not in path.parts]
    parts += [path.read_text(encoding="utf-8") for path in (ROOT / "backend" / "apps").rglob("templates/**/*.html")]
    parts += [path.read_text(encoding="utf-8") for path in (ROOT / "backend" / "apps").rglob("admin*.py")]
    return "\n".join(parts)


def test_every_button_and_menu_entry_a_page_names_exists():
    screens, menu, wrong = screen_sources(), read("scripts/installer/install-entry.sh"), []
    verb = r"\b(?:[Pp]ress|[Tt]ick|[Cc]lick|[Cc]hoose|[Ss]elect|[Oo]pen|[Uu]se)\s+\*\*([^*]+)\*\*"
    for name in living_pages():
        for label in re.findall(verb, read(name)):
            label = " ".join(label.split())
            if label in ELSEWHERE:
                continue
            if re.match(r"\d\) ", label):
                wrong += [] if label in menu else [f"{name}: {label}"]
                continue
            for part in re.split(r" (?:>|→) |, ", label):
                # "(space name)" on a page stands for the name the screen fills in.
                real = re.escape(part.strip(" .:").replace("...", "…")).replace(r"\(space\ name\)", r"\$\{.{1,40}?\}")
                wrong += [] if re.search(real, screens) else [f"{name}: {label}"]
    assert wrong == [], wrong


def test_settings_paths_use_the_settings_menu_groups():
    # Settings > Group > Page: the group must own the page, by the names in the settings menu.
    groups = re.findall(r"label: t`([^`]+)`, items: \[([^\]]*)\]", read("frontend/src/features/staff/settingsSections.ts"))
    catalog = read("frontend/src/features/staff/settingsHubCatalog.ts")
    owned = {}
    for label, items in groups:
        ids = [item.removeprefix("tab:") for item in re.findall(r'"([^"]+)"', items)]
        titles = [re.findall(rf'^  "?{re.escape(item)}"?: \[t`([^`]+)`', catalog, re.M) for item in ids]
        owned[label] = {title for found in titles for title in found}
    assert len(owned) >= 7
    wrong = [f"{name}: {group} > {page}" for name in living_pages()
             for group, page in re.findall(r"\*\*Settings > ([^*>]+) > ([^*>]+?)(?: > [^*]*)?\*\*", read(name))
             if page.replace("…", "") not in owned.get(group, set())]
    assert wrong == [], wrong


def test_an_offsite_copy_can_be_brought_back_to_an_empty_server():
    page = section("docs/how-to/offsite-backups.md", "Bring a copy back to a new server")
    assert "--credentials-file /var/lib/spaceworks/ops/work/" in page and "import-backup" in page
    # An empty server has no destination of that name.
    assert "--destination" not in page
    required = re.search(r"\{(\"bucket\"[^}]*)\}", read("backend/apps/backup/management/commands/fetch_offsite_archive.py"))
    for key in ("bucket", "access_key_id", "secret_access_key"):
        assert f'"{key}"' in page and (not required or key in required[1])


def test_a_locked_out_superadmin_gets_a_command_that_works():
    page = section("docs/how-to/staff-and-superadmin-mfa.md", "A superadmin is locked out")
    assert f"{ONE_OFF}changepassword" in page and "reset_superadmin_mfa" in page
    # recover_superadmin refuses unless a restore has just finished.
    assert "The deployment is not quarantined." in read("backend/apps/backup/management/commands/recover_superadmin.py") + \
        "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "backend/apps/backup").glob("*.py"))
    assert f"{ONE_OFF}recover_superadmin" not in page


@pytest.mark.parametrize("name", ["docs/how-to/offsite-backups.md", "docs/how-to/move-a-space.md"])
def test_backup_commands_keep_their_files_where_the_host_can_reach_them(name):
    for path in re.findall(r"--output (\S+)", read(name)):
        assert path.startswith("/var/lib/spaceworks/ops/work/"), path
    assert DOCS.exists()
