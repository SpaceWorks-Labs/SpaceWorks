"""The committed English catalogue matches a fresh makemessages run (msgids only)."""
import ast
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
PO = BACKEND / "locale/en/LC_MESSAGES/django.po"
MAKEMESSAGES = [sys.executable, "manage.py", "makemessages", "-l", "en", "--no-obsolete", "--no-location",
                "--ignore=tests/*", "--ignore=staticfiles/*", "--ignore=scripts/*"]


def _canonical_catalogue(path):
    text = subprocess.check_output(
        ["msgcat", "--no-wrap", "--sort-output", str(path)], encoding="utf-8",
    )
    return "".join(
        line for line in text.splitlines(keepends=True)
        if not line.startswith(('"POT-Creation-Date: ', "#, "))  # gettext versions guess format flags differently
    )


@pytest.mark.skipif(
    not all(shutil.which(command) for command in ("xgettext", "msgcat")),
    reason="GNU gettext is not installed",
)
def test_committed_po_has_every_extracted_message(tmp_path):
    original = PO.read_bytes()
    committed = tmp_path / "committed.po"
    committed.write_bytes(original)
    try:
        subprocess.run(MAKEMESSAGES, cwd=BACKEND, check=True, capture_output=True)
        fresh = _canonical_catalogue(PO)
    finally:
        PO.write_bytes(original)
    assert fresh == _canonical_catalogue(committed)


def test_no_text_is_translated_inside_an_f_string():
    """Older xgettext does not look inside an f-string, so such a text would never reach a translator."""
    names = {"_", "gettext", "ngettext", "pgettext", "npgettext", "gettext_lazy", "ngettext_lazy"}
    found = []
    for path in sorted((BACKEND / "apps").rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        if "gettext" not in source:
            continue
        for outer in ast.walk(ast.parse(source)):
            if not isinstance(outer, ast.JoinedStr):
                continue
            found += [f"{path.relative_to(BACKEND).as_posix()}:{call.lineno}" for call in ast.walk(outer)
                      if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id in names
                      and call.args and isinstance(call.args[0], ast.Constant)]
    assert found == []


def test_only_the_official_catalogues_are_committed():
    assert sorted(p.name for p in (BACKEND / "locale").iterdir()) == ["de", "en"]
    assert "msgid" in PO.read_text(encoding="utf-8")
