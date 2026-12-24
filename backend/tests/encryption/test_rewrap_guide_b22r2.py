"""backend-B22-r2 F3 (decision 2245): the rotation guide and the command's last word. DB-free."""

import re
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.conf import settings
from django.core.management.base import CommandError

from apps.encryption.management.commands import rewrap_pii_keys
from apps.encryption.services import CURRENT, PREVIOUS, UNREADABLE

DOCS = Path(settings.BASE_DIR).parent / "docs"


def _in_order(text, *steps):
    at = -1
    for step in steps:
        found = text.find(step, at + 1)
        assert found > at, f"missing or out of order: {step}"
        at = found


def test_the_guide_backs_up_first_and_removes_the_old_key_last():
    guide = (DOCS / "how-to" / "rotate-keys.md").read_text(encoding="utf-8")
    section = re.split(r"\n## ", guide.split("## The key-encryption key", 1)[1])[0]
    _in_order(section, "scripts/backup-now.sh", "vault", "openssl rand", "Move the value of `PII_MASTER_KEY`",
              "--dry-run", "### 4. Check", "--dry-run", "### 5. Only then remove", "`PII_MASTER_KEY_PREVIOUS=`",
              "--dry-run", "health/readiness", "### Restoring a backup made before the rotation",
              "`archive_key_unavailable`", "`archive_key_mismatch`")
    runbook = (DOCS / "scoped-pii-encryption.md").read_text(encoding="utf-8")
    _in_order(runbook.split("**Local KEK:**", 1)[1], "scripts/backup-now.sh", "configure new `PII_MASTER_KEY`",
              "Check with a last", "Remove the previous")


def _report(monkeypatch, keys):
    rows = [SimpleNamespace(makerspace_id=1, version=n, status=status, state=state)
            for n, (status, state) in enumerate(keys, 1)]
    monkeypatch.setattr(rewrap_pii_keys.Command, "_keys", staticmethod(lambda: rows))
    monkeypatch.setattr(rewrap_pii_keys, "LocalMasterKeyBroker", lambda: None)
    monkeypatch.setattr(rewrap_pii_keys, "wrapping_state", lambda key, _broker: key.state)
    out = StringIO()
    rewrap_pii_keys.Command(stdout=out, stderr=StringIO())._report(dry_run=True)
    return out.getvalue()


@pytest.mark.parametrize(("retired", "says", "never"), [
    (CURRENT, "can be removed", "neither"),
    (UNREADABLE, "kept backup of a space", "can be removed"),
    (PREVIOUS, "Do not remove", "can be removed"),
])
def test_the_old_key_can_go_only_when_every_key_opens(monkeypatch, retired, says, never):
    text = _report(monkeypatch, [("active", CURRENT), ("disabled", retired)])
    assert says in text and never not in text


def test_a_key_in_use_that_opens_with_neither_secret_is_an_error(monkeypatch):
    with pytest.raises(CommandError, match="neither master key"):
        _report(monkeypatch, [("rotated", UNREADABLE)])
