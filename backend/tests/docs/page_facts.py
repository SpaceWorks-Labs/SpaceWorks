"""What the product really offers, read from its source: command options, script options and screen labels.

No Django and no database. The checkers take a line or a label and return what is wrong with it.
"""
import ast
import functools
import re
import shlex

from tests.docs.test_people_docs import ROOT

GLOBAL = {"--help", "--settings", "--traceback", "--verbosity", "--no-color", "--skip-checks"}
APPS, SCREENS = ROOT / "backend" / "apps", ROOT / "frontend" / "src"
VALUE = "VALUE"


def _literal(node):
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError):
        return None


def _arguments(source):
    """[(names, choices or None, required, takes a value)] for each add_argument call."""
    found = []
    for call in ast.walk(ast.parse(source)):
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "add_argument"):
            continue
        names = [name for name in map(_literal, call.args) if isinstance(name, str)]
        extra = {item.arg: _literal(item.value) for item in call.keywords}
        found.append((names, extra.get("choices"), bool(extra.get("required")),
                      not str(extra.get("action", "")).startswith(("store_", "count"))))
    return found


@functools.cache
def command_arguments():
    """{command: its arguments}; the arguments of a shared base class or helper in another file count too."""
    known = {}
    for path in APPS.rglob("management/commands/*.py"):
        source = path.read_text(encoding="utf-8")
        found = _arguments(source)
        for module in re.findall(r"^from ((?:apps|config)\.[\w.]+|\.[\w.]*) import", source, re.M):
            base = path.parent if module.startswith(".") else ROOT / "backend"
            target = base.joinpath(*module.strip(".").split(".")).with_suffix(".py")
            if target.is_file():
                text = target.read_text(encoding="utf-8")
                found += _arguments(text) if "def add_arguments" in text or "def add_" in text else []
        known[path.stem] = found
    return known


def words(text):
    text = re.sub(r"<[^<>]*>", VALUE, text)
    text = re.split(r"\s#\s|\s(?:&&|\|\||\||>|<|;)\s", text)[0]
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()


def command_problems(command, rest, complete=False):
    """What is wrong with the words after `manage.py <command>`; complete also asks for required options."""
    arguments = command_arguments()[command]
    options = {name: item for item in arguments for name in item[0] if name.startswith("-")}
    positional = [item for item in arguments if item[0] and not item[0][0].startswith("-")]
    wrong, used, plain, tokens = [], set(), [], [word.strip("[]") for word in words(rest)]
    while tokens:
        word = tokens.pop(0)
        if not word.startswith("--"):
            plain += [word] if word and not word.startswith("-") else []
            continue
        name, _, value = word.partition("=")
        used.add(name)
        if name in GLOBAL:
            continue
        if name not in options:
            wrong.append(name)
            continue
        _names, choices, _required, takes = options[name]
        if takes and not value and tokens and not tokens[0].startswith("--"):
            value = tokens.pop(0)
        if choices and value and value != VALUE and not set(value.split("|")) <= {str(item) for item in choices}:
            wrong.append(f"{name} {value}")
    if positional and positional[0][1] and plain and plain[0] != VALUE and plain[0] not in positional[0][1]:
        wrong.append(plain[0])
    if complete:
        wrong += [f"{names[0]} is missing" for names, _choices, required, _takes in arguments
                  if required and not used & set(names)]
    return wrong


@functools.cache
def script_options(name):
    """The options a script reads, in its own file or in one it loads; None when it passes everything on."""
    path = ROOT / name
    source = path.read_text(encoding="utf-8")
    if path.suffix == ".py":
        if "cloud_setup" in source:
            source += "\n" + (ROOT / "scripts/cloud_setup/cli.py").read_text(encoding="utf-8").replace("from __future__ import annotations", "")
        return {option for names, *_rest in _arguments(source) for option in names} | {"--help"}
    if path.name in ("spaceworks-compose.sh", "dev.sh"):
        return None
    loaded = [source]
    for other in set(re.findall(r"([\w-]+\.sh)", source)) - {path.name}:
        loaded += [file.read_text(encoding="utf-8") for file in
                   (ROOT / "scripts" / other, ROOT / "scripts" / "installer" / other) if file.is_file()]
    found = {"--help"}
    for text in loaded:
        for label in re.findall(r"(?:^|;;|\bin)\s*((?:-[\w=*-]+\s*\|\s*)*-[\w=*-]+)\)", text, re.M):
            found |= {option.strip().split("=")[0] for option in label.split("|")}
        found |= set(re.findall(r"[!=]=\s*[\"']?(--[a-z][\w-]*)", text))
    return found


def script_problems(name, rest):
    known = script_options(name)
    return [] if known is None else [word for word in (item.strip("[]").split("=")[0] for item in words(rest))
                                     if re.match(r"--[a-z]", word) and word not in known]


def plain_label(text):
    """One spelling for a label on a page and in the source: no filled-in names, no trailing marks."""
    text = re.sub(r"\$\{(?:[^{}]|\{[^{}]*\})*\}|\{[^{}]*\}|<[^<>]*>|%\(\w+\)s|%s", "\0", text)
    text = re.sub(r"\([a-z][a-z ]* name\)", "\0", text).replace("...", "…")
    return " ".join(text.split()).strip(" .:…↗")


@functools.cache
def labels():
    found = set()
    for path in SCREENS.rglob("*.ts*"):
        if ".test." in path.name or "generated" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        found |= set(re.findall(r"\b(?:t|msg)`((?:[^`\\]|\\.)*)`", text))
        found |= set(re.findall(r"\bmessage:\s*[\"']([^\"'\n]+)[\"']", text))
        found |= set(re.findall(r"<Trans>(.*?)</Trans>", text, re.S))
    for path in APPS.rglob("*.py"):
        if "migrations" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        found |= set(re.findall(r"(?:\b_|gettext\w*)\(\s*[\"']([^\"'\n]+)[\"']", text))
        found |= set(re.findall(r"(?:description|short_description|verbose_name\w*|label|title)\s*=\s*[\"']([^\"'\n]+)[\"']", text))
    for path in APPS.rglob("templates/**/*.html"):
        text = path.read_text(encoding="utf-8")
        found |= set(re.findall(r"{%\s*(?:trans|translate)\s+[\"']([^\"']+)[\"']", text))
        found |= set(re.findall(r">\s*([^<>{}\n]+?)\s*<", text))
    found = {plain_label(text) for text in found}
    # "Save shelf check (3 marked)": a page may leave out a count or name in brackets at the end.
    return found | {re.sub(r" \([^()]*\0[^()]*\)$", "", text) for text in found}


def label_problem(label, known=None):
    """Whether no screen has exactly this label."""
    return plain_label(label) not in (labels() if known is None else known)
