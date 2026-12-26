"""A superadmin who sets their own password on the user page keeps this browser (database-free order of steps)."""

from types import SimpleNamespace

from apps.accounts import control_password


class Session(dict):
    def __init__(self, steps):
        super().__init__(_auth_user_id="1")
        self.steps = steps

    def cycle_key(self):
        self.steps.append("new session")


def _steps(monkeypatch, *, own):
    steps = []
    actor, other = SimpleNamespace(pk=1, credential_generation=4), SimpleNamespace(pk=2, credential_generation=9)
    monkeypatch.setattr(control_password.device_memory, "lookup", lambda *args: None)
    monkeypatch.setattr(control_password.device_memory, "restore", lambda device: None)
    monkeypatch.setattr(control_password, "revoke_sessions_only", lambda *args, **kwargs: steps.append("all ended"))
    monkeypatch.setattr(control_password.audit, "record", lambda *args, **kwargs: None)
    monkeypatch.setattr(control_password.security_alerts, "password_changed", lambda user: None)
    request = SimpleNamespace(user=actor, session=Session(steps))
    control_password.password_was_set(request, actor if own else other)
    return steps, request.session


def test_the_own_browser_gets_a_new_session_after_all_were_ended(monkeypatch):
    steps, session = _steps(monkeypatch, own=True)
    assert steps == ["all ended", "new session"]
    assert session["credential_generation"] == 4


def test_somebody_elses_password_leaves_this_browser_as_it_is(monkeypatch):
    steps, session = _steps(monkeypatch, own=False)
    assert steps == ["all ended"] and "credential_generation" not in session
