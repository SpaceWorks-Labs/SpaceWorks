"""Messages about personal data access say it in words people know, not "PII" (B08-r3 L1). No database."""
import ast
import re
from pathlib import Path

import pytest

APPS = Path(__file__).resolve().parents[2] / "apps"
SCREENS = ("accounts/pii_access.py", "accounts/pii_presentation.py", "accounts/views_pii_access.py",
           "accounts/platform_tenant_pii.py", "makerspaces/admin_security.py", "data_export/pii_window.py",
           "tenant_migration/move_window.py")


def _said(tree):
    """Strings handed to a translation function, and the default text of an API error."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "").startswith("gettext"):
            yield from (part.value for part in node.args if isinstance(part, ast.Constant))
        elif isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "default_detail":
            yield from (part.value for part in ast.walk(node.value) if isinstance(part, ast.Constant))


@pytest.mark.parametrize("name", SCREENS)
def test_a_message_never_says_pii(name):
    said = list(_said(ast.parse((APPS / name).read_text(encoding="utf-8"))))
    assert said and not [text for text in said if "PII" in str(text)]


def test_the_security_page_never_says_pii():
    page = (APPS / "makerspaces/templates/admin/makerspaces/security_settings.html").read_text(encoding="utf-8")
    assert not re.findall(r"\bPII\b", page)
