"""A page may only use a command option, script option or button name exactly as the product has it (aud-docs-people r3 F7)."""
import re

import pytest

from tests.docs.page_facts import (command_arguments, command_problems, label_problem, plain_label, script_options,
                                   script_problems)
from tests.docs.test_docs_name_real_things import ELSEWHERE, lines, living_pages
from tests.docs.test_people_docs import ROOT, read

VERB = r"\b(?:[Pp]ress|[Tt]ick|[Cc]lick|[Cc]hoose|[Ss]elect|[Oo]pen|[Uu]se)\s+\*\*([^*]+)\*\*"
MANAGE = r"manage\.py ([a-z][a-z0-9_]+)([^`]*)"
SCRIPT = r"(?:(?<![\w/.-])(?:\./)?|https://\S+/)((?:scripts/[\w./-]+|install|setup)\.(?:sh|py))\b([^`]*)"
PIPED = r"^\s*\\?\|\s*(?:\S+=\S+ )*(?:sudo )?(?:sh|bash)(?: -s --)?"
# Other products' buttons, and words in bold that are no button.
OTHER = ELSEWHERE | {"Authorize", "PowerShell", "URL", "Admin", "data export"}


def commands_on(name):
    """(command, its words, whether the line is a complete command in a code block)."""
    block = False
    for line in lines(name):
        if re.match(r"\s*```", line):
            block = not block
            continue
        for command, rest in re.findall(MANAGE, line):
            yield command, rest, block and not re.search(r"\.\.\.|…", rest)


def script_words(script, rest):
    return ("scripts/installer/standalone-install.sh" if script == "install.sh" else script), re.sub(PIPED, "", rest)


def test_every_option_and_choice_of_a_command_exists():
    known = command_arguments()
    assert len(known) > 60
    wrong = [f"{name}: {command} {problem}" for name in living_pages() for command, rest, complete in commands_on(name)
             if command in known for problem in command_problems(command, rest, complete)]
    assert wrong == [], wrong


def test_every_option_of_a_script_exists():
    wrong = []
    for name in living_pages():
        for line in lines(name):
            for found in re.findall(SCRIPT, line):
                script, rest = script_words(*found)
                if (ROOT / script).is_file():
                    wrong += [f"{name}: {script} {option}" for option in script_problems(script, rest)]
    assert wrong == [], wrong


def test_every_button_a_page_names_is_a_whole_label():
    menu, wrong = read("scripts/installer/install-entry.sh"), []
    for name in living_pages():
        for label in re.findall(VERB, read(name)):
            label = " ".join(label.split())
            if label in OTHER or len(label) == 1 or not label_problem(label):
                continue
            if re.match(r"\d\) ", label):
                wrong += [] if label in menu else [f"{name}: {label}"]
                continue
            wrong += [f"{name}: {label}" for part in re.split(r" (?:>|→) |, ", label)
                      if part not in OTHER and label_problem(part)]
    assert wrong == [], wrong


@pytest.mark.parametrize(("command", "rest", "says"), [
    ("import_portable_tenant_dump", "--archive a --sha256 b --actor-id 1 --actor 1", ["--actor"]),
    ("backup_keys", "rotat --kind platform", ["rotat"]),
    ("backup_keys", "rotate --kind platfrom", ["--kind platfrom"]),
    ("import_portable_tenant_dump", "--archive a --sha256 b", ["--actor-id is missing"]),
    ("backup_keys", "rotate --kind platform --actor-id <superadmin id>", []),
])
def test_a_wrong_command_is_reported(command, rest, says):
    assert command_problems(command, rest, complete=True) == says


@pytest.mark.parametrize(("line", "says"), [
    ("bash scripts/update.sh --rollbak", ["--rollbak"]), ("bash scripts/update.sh --rollback", []),
    ("curl -fsSL https://example.org/install.sh | sh -s -- --resum", ["--resum"]),
    ("curl -fsSL https://example.org/install.sh | sh -s -- --resume", []),
    ("bash scripts/move-space.sh import ~/move.tar.age --sha <code>", ["--sha"])])
def test_a_wrong_script_option_is_reported(line, says):
    assert script_problems(*script_words(*re.findall(SCRIPT, line)[0])) == says


def test_a_part_of_a_label_is_not_the_label():
    known = {plain_label(text) for text in ("Confirm the copy", "Stop the import of ${tenantName} for good", "Export…")}
    assert [label for label in ("Confirm", "Confirm the copy", "confirm the copy", "Stop the import for good",
                                "Stop the import of (space name) for good", "Export") if label_problem(label, known)] == [
        "Confirm", "confirm the copy", "Stop the import for good"]
    assert label_problem("useState") and script_options("scripts/spaceworks-compose.sh") is None
