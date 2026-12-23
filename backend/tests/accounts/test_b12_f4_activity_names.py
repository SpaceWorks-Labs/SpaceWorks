"""B12 F4: the security activity page must name actions that are really written."""

from pathlib import Path

from apps.accounts.security_activity import SECURITY_ACTIONS

APPS = Path(__file__).resolve().parents[2] / "apps"


def test_every_listed_action_is_written_somewhere():
    text = "".join(
        path.read_text(encoding="utf-8") for path in APPS.rglob("*.py")
        if "migrations" not in path.parts and path.name != "security_activity.py"
        and not path.name.startswith("presentation"))
    assert sorted(name for name in SECURITY_ACTIONS if f'"{name}"' not in text) == []
    assert {"member.phone_verified", "member.phone_unlinked", "auth.logout_all", "account.session_revoked",
            "auth.not_me_used", "auth.passkey_registered", "auth.passkey_removed"} <= SECURITY_ACTIONS
