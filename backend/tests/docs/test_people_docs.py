"""The docs for people stay reachable, resolve, and agree with the installer and the app.

No Django and no database: every fact is read from the file that owns it.
"""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
DOCS = ROOT / "docs"
sys.path.insert(0, str(ROOT / "scripts" / "ci"))
import check_docs  # noqa: E402

QUICK = "docs/hosting/quick-install.md"
INSTALL = "docs/install-and-update.md"
# Generated or historical folders with their own indexes, and a page that describes the design system.
OWN_INDEX = ("frontend-pages/", "decisions/")
# Placeholder anchors inside a page that is a writing template.
ANCHOR_EXEMPT = OWN_INDEX + ("ux-rules.md",)


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_the_backup_guide_says_how_to_back_up_another_way():
    text = read("docs/hosting/backups.md")
    assert "`BACKUPS_TAKEN_ELSEWHERE=true`" in text and "`bash scripts/apply-settings.sh`" in text


def section(name, heading):
    """The text under one heading, up to the next heading of the same or a higher level."""
    match = re.search(rf"^(#+) {re.escape(heading)}\s*$", read(name), re.M)
    assert match, f"{name} has no heading '{heading}'"
    rest = read(name)[match.end():]
    return re.split(rf"^#{{1,{len(match[1])}}} ", rest, maxsplit=1, flags=re.M)[0]


def links(path):
    _, body, offset = check_docs.parse(path)
    for kind, line, text in check_docs.blocks(body):
        if kind == "prose":
            for target in re.findall(r"\]\(([^)\s]+)", re.sub(r"`[^`]*`", "", text)):
                if not re.match(r"(https?|mailto|tel):", target):
                    yield line + offset, target


def pages():
    return {path.resolve(): path.relative_to(DOCS).as_posix() for path in DOCS.rglob("*.md")}


def test_every_page_is_reachable_from_the_index():
    known, seen, queue = pages(), set(), [(DOCS / "README.md").resolve()]
    while queue:
        path = queue.pop()
        if path in seen:
            continue
        seen.add(path)
        for _, target in links(path):
            found = (path.parent / target.split("#")[0]).resolve()
            if found in known:
                queue.append(found)
    assert sorted(name for path, name in known.items()
                  if path not in seen and not name.startswith(OWN_INDEX)) == []


def test_every_link_and_anchor_resolves():
    broken = []
    for path, name in pages().items():
        if name.startswith(ANCHOR_EXEMPT):
            continue
        for line, target in links(path):
            file, _, anchor = target.partition("#")
            found = (path.parent / file).resolve() if file else path
            if not found.exists():
                broken.append(f"{name}:{line} {target}")
            elif anchor and found.suffix == ".md" and anchor.lower() not in check_docs.anchors(found):
                broken.append(f"{name}:{line} {target}")
    assert broken == []


def test_the_role_tables_name_every_built_in_role():
    from apps.makerspaces.role_catalog import ROLE_CATALOG
    for name in ("README.md", "docs/README-HOSTING.md"):
        rows = re.findall(r"^\| \*\*([A-Z][A-Za-z ]+)\*\* \|", read(name), re.M)
        missing = [role.name for role in ROLE_CATALOG if role.name not in rows]
        assert missing == [], name


def test_the_manual_promises_only_checks_that_exist():
    from apps.operations.platform_checks import PROBLEM_CHECKS
    said = re.search(r"every 15 minutes: ([^.]+)\.", read("docs/operator-manual.md")).group(1)
    for word, key in (("backups", "backup"), ("off-site copies", "offsite"), ("scheduler", "scheduler"),
                      ("email", "email"), ("storage", "storage"), ("domain", "domain")):
        assert word in said and key in {check.key for check in PROBLEM_CHECKS}
    assert "updates" not in said


def test_only_quick_install_says_where_windows_runs():
    # The installer refuses native Windows. One page says so, so the rule cannot drift again.
    assert "Windows is not supported directly" in read("scripts/installer/standalone-install.sh")
    assert "WSL2" in read(QUICK)
    assert "Windows Git Bash" not in read("scripts/installer/host-preflight.sh")
    for name in ("README.md", "docs/README.md", "docs/setup-for-makerspaces.md",
                 "docs/guide/getting-started.md", "docs/guide/faq.md", "docs/tutorials/first-makerspace.md"):
        assert not re.search(r"Git Bash|WSL", read(name)), f"{name} restates the Windows rule; link {QUICK}"
    # install-and-update.md keeps one section, for installs that already run natively.
    outside = read(INSTALL).replace(section(INSTALL, "Windows support boundary"), "")
    assert "Git Bash" not in outside


def test_the_rerun_menu_is_complete_and_lives_on_one_page():
    menu = read("scripts/installer/install-entry.sh")
    first, last, default = re.search(r"Choose (\d)-(\d) \[(\d)\]", menu).groups()
    rows = dict(re.findall(r"^\| \*\*(\d)\*\* \| (.+) \|$", section(QUICK, "Running it again"), re.M))
    assert sorted(rows) == [str(n) for n in range(int(first), int(last) + 1)]
    assert "(the default)" in rows[default]
    shown = re.findall(r"^    .  (\d)\) ", menu, re.M)
    assert shown == [str(n) for n in range(int(first), int(last) + 1)]  # in order (persona-fx-backup F12)
    for word, number in (("web address", "9"), ("Roll back", "8"), ("outside services", "7"), ("control panel", "6"), ("deploys", "5")):
        assert re.search(rf"{number}\) [^']*{word}", menu)
        assert word in rows[number]
    for name, heading in ((INSTALL, "Running the installer again"), ("docs/hosting/upgrades.md", "The installer menu")):
        text = section(name, heading)
        assert "quick-install.md#running-it-again" in text
        assert not re.search(r"^\d\. ", text, re.M), f"{name} lists the menu again; link {QUICK}"


@pytest.mark.parametrize("name", [QUICK, INSTALL])
def test_every_installer_flag_is_documented(name):
    source = read("scripts/installer/install-entry.sh") + read("scripts/installer/standalone-install.sh")
    flags = set(re.findall(r"(?:^\s*|;; |\|)(--[a-z][a-z-]+)(?:=\*)?(?=[)|])", source, re.M))
    assert {"--bootstrap-python", "--dry-run", "--resume"} <= flags
    table = section(name, "Options")
    assert sorted(flag for flag in flags if not re.search(rf"[` ]{flag}\b", table)) == []


def test_beginner_pages_start_with_quick_setup_and_its_questions():
    questions = read("scripts/setup-questions.sh")
    assert "'Use quick setup?' Y" in questions
    listed = section(QUICK, "What it asks").split("Answer **n**")[0]
    for name, text in (
        (QUICK, listed),
        ("setup-for-makerspaces", section("docs/setup-for-makerspaces.md", "Step 3 — Answer the setup questions")
         .split("### The long way")[0]),
        ("getting-started", section("docs/guide/getting-started.md", "2. Answer the setup questions")
         .split("### The setup areas")[0]),
        ("first-makerspace", section("docs/tutorials/first-makerspace.md", "Part 1: Install")),
    ):
        text = text.lower()
        assert "use quick setup? [y/n]" in text, name
        for word in ("web address", "area", "timezone", "email", "website", "makerspace"):
            assert word in text, f"{name} leaves out {word}"


def test_removed_setup_questions_are_not_described():
    for name in ("docs/setup-for-makerspaces.md", "docs/guide/getting-started.md", INSTALL):
        text = read(name)
        assert "accounts/anyone" not in text and "signed-in account, or anyone." not in text, name
        assert "staff MFA [y/N]" not in text and "(MFA) for staff?" not in text, name


@pytest.mark.parametrize("name", ["README.md", QUICK, INSTALL, "docs/hosting/index.md", "docs/setup-for-makerspaces.md"])
def test_the_scanner_memory_is_stated_with_the_requirements(name):
    assert "at least 3 GiB of RAM" in read("scripts/installer/setup-scan.sh")
    assert re.search(r"3 GB more", read(name))


def test_role_lists_name_every_built_in_role():
    names = re.findall(r'^    RoleDefinition\([^,]+, "([^"]+)"', read("backend/apps/makerspaces/role_catalog.py"), re.M)
    assert len(names) == 10
    intro = read("docs/USER-MANUALS.md").split("## What changed")[0]
    table = section("docs/guide/getting-started.md", "5. Meet the roles")
    glossary = next(line for line in read("docs/guide/glossary.md").splitlines() if line.startswith("| **Role** |"))
    for role in names:
        assert role in intro and role in glossary, role
        assert f"| {role} |" in table, role


def test_every_environment_example_is_documented():
    # Development only: production refuses them, so operators must not go looking for them.
    dev_only = {"EVENT_REGISTRATION_CREDENTIAL_DEV_KEY", "RAZORPAY_API_ROOT", "WEBHOOK_TEST_RECEIVER"}
    names = set(re.findall(r"^#?\s?([A-Z][A-Z0-9_]{3,})=", read(".env.example"), re.M)) - dev_only
    assert "SPACEWORKS_WEB_MEM_LIMIT" in names
    docs = "\n".join(path.read_text(encoding="utf-8") for path in DOCS.glob("environment-*.md"))
    assert sorted(name for name in names if not re.search(rf"\b{name}\b", docs)) == []


def test_memory_limit_defaults_match_the_example_file():
    documented = dict(re.findall(r"^\| `(SPACEWORKS_\w+_MEM_LIMIT)` \| `(\w+)` \|", read("docs/environment-operations.md"), re.M))
    assert documented == dict(re.findall(r"^# (SPACEWORKS_\w+_MEM_LIMIT)=(\w+)", read(".env.example"), re.M))


@pytest.mark.parametrize(("guide", "label", "source"), [
    ("superadmin", "Make a space read-only when an invoice is overdue past its grace period",
     "frontend/src/features/staff/platformSpaces/BillingSettingsSection.tsx"),
    ("organization-admin", "You're in", "frontend/src/features/organizations/OrganizationInvitationRedeemPage.tsx"),
    ("organization-admin", "Open organizations", "frontend/src/features/organizations/OrganizationInvitationRedeemPage.tsx"),
    ("machine-manager-and-technician", "Create calendar link",
     "frontend/src/features/staff/panels/machine/MaintenanceFeedControl.tsx"),
    ("machine-manager-and-technician", "Give access", "frontend/src/features/machine-access/MachineAccessGrantForm.tsx"),
    ("machine-manager-and-technician", "Open to all members", "frontend/src/features/machine-access/OpenToAllToggle.tsx"),
    ("handover-desk", "Pickups", "frontend/src/features/staff/staffTabLabels.ts"),
])
def test_role_guides_use_the_labels_on_screen(guide, label, source):
    assert f"**{label}**" in read(f"docs/user-guides/{guide}.md")
    assert label in read(source)


def test_setup_and_the_area_table_leave_out_retired_machine_certifications():
    script = read("scripts/setup-area-questions.sh")
    table = next(line for line in read("docs/MODULES.md").splitlines() if line.startswith("| Machines | `machines`"))
    for key in ("machines.certifications", "machines.certification_reminders", "machines.induction_events"):
        assert key not in script and key not in table, key


@pytest.mark.parametrize("name", ["README.md", "docs/release-1.0.0.md", "CHANGELOG.md"])
def test_the_phone_apps_are_not_described_as_released(name):
    text = read(name)
    assert not re.search(r"SpaceWorks-(Android|iOS)/releases", text)
    assert not re.search(r"apps are shown as released", text)


def test_the_language_order_follows_the_app():
    app = read("frontend/src/lib/i18n.ts")
    assert not re.search(r"navigator\.languages?", app), "the app now reads the browser language: update docs/i18n.md"
    assert "never look at the browser's language" in read("docs/i18n.md")


@pytest.mark.parametrize("name", ["README.md", QUICK, INSTALL, "docs/README.md", "docs/hosting/index.md",
                                  "docs/guide/getting-started.md", "docs/setup-for-makerspaces.md"])
def test_install_pages_do_not_offer_a_mac_as_the_server(name):
    assert "macOS cannot run a SpaceWorks server" in read("scripts/installer/install-entry.sh")
    assert not re.search(r"(or|on) (a Mac|macOS) with\s+Docker|\*\*macOS:\*\*|brew install", read(name))
