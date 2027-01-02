"""An action of an account may not weaken the link of an open alert (``account_undo_rules``). Without a database."""

import ast
from contextlib import nullcontext
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.db.models.query import QuerySet
from django.urls import get_resolver
from django.utils import timezone

from apps.accounts import account_access_kinds as kinds
from apps.accounts import account_deletion_credentials, account_merge_authority, account_merge_eligibility
from apps.accounts import account_merge_proofs, account_undo_rules, email_change_undo, security_not_me
from apps.accounts import security_not_me_links, security_not_me_methods
from apps.accounts.models import AccountMergeIntent, SecurityAlert, User

NOW = timezone.now()
UNSAFE = ("post", "put", "patch", "delete")


def _routes(patterns, prefix=""):
    for item in patterns:
        path = prefix + str(item.pattern)
        if hasattr(item, "url_patterns"):
            yield from _routes(item.url_patterns, path)
        else:
            yield path, item.name, getattr(item.callback, "cls", None) or getattr(item.callback, "view_class", None)


def test_every_action_of_the_sign_in_routes_has_a_row():
    found = {name for path, name, view in _routes(get_resolver().url_patterns)
             if path.startswith("api/v1/auth/") and view and any(hasattr(view, method) for method in UNSAFE)}
    assert "auth-account-deletion" in found and "auth-account-merge-confirm" in found
    assert found - set(account_undo_rules.ACTIONS) == set(), "Decide in account_undo_rules what these do to an open alert"
    assert set(account_undo_rules.ACTIONS) - found == set(), "These no longer exist"
    decisions = {account_undo_rules.NOTHING, account_undo_rules.ADDED, account_undo_rules.REMOVED,
                 account_undo_rules.GUARDED}
    assert all(decision in decisions and why for decision, why in account_undo_rules.ACTIONS.values())


@pytest.fixture
def queries(monkeypatch):
    """Answers each query by its table and keeps the SQL of what is asked, deleted and updated."""
    state = SimpleNamespace(open=False, deleted=[], asked=[], updated=[], rows={})

    def exists(rows):
        state.asked.append(str(rows.query))
        return state.open if rows.model is SecurityAlert else state.rows.get(rows.model._meta.label, False)

    monkeypatch.setattr(QuerySet, "exists", exists)
    monkeypatch.setattr(QuerySet, "delete", lambda rows: state.deleted.append(str(rows.query)))
    monkeypatch.setattr(QuerySet, "update", lambda rows, **kw: state.updated.append((rows.model._meta.label, kw)) or 1)
    return state


def test_deletion_only_ever_removes_expired_alerts(queries):
    for queries.open in (False, True):
        email_change_undo.discard_alerts(User(pk=7), NOW)
        assert '"expires_at" <=' in queries.deleted.pop().split("WHERE", 1)[1]
    assert queries.asked == []  # whatever is open


def test_the_purge_waits_for_every_open_alert(monkeypatch):
    asked = []
    monkeypatch.setattr(QuerySet, "first", lambda rows: asked.append(str(rows.query)) or NOW)
    assert email_change_undo.last_expiry(User(pk=7), NOW) == NOW
    where = asked[0].split("WHERE", 1)[1]
    assert '"used_at" IS NULL' in where and '"expires_at" >' in where and "previous_email" not in where


def test_deletion_leaves_the_alerts_to_that_rule():
    tree = ast.parse(Path(account_deletion_credentials.__file__).read_text(encoding="utf-8"))
    assert "accounts.SecurityAlert" not in {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant)}
    assert "discard_alerts" in {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}


def test_deletion_tells_every_address_that_can_still_undo_and_the_present_one(monkeypatch):
    told = []
    monkeypatch.setattr(email_change_undo, "_links",
                        lambda user, now: SimpleNamespace(values_list=lambda *a, **k: ["b@x.test", "a@x.test", "b@x.test"]))
    monkeypatch.setattr(email_change_undo, "tell", lambda user, address, what: told.append((address, what)))
    email_change_undo.tell_of_deletion(User(pk=7, email="now@x.test", email_verified_at=NOW), NOW)
    assert told == [("a@x.test", "deletion"), ("b@x.test", "deletion"), ("now@x.test", "deletion_own")]
    told.clear()
    email_change_undo.tell_of_deletion(User(pk=7, email="unproven@x.test"), NOW)
    assert "unproven@x.test" not in dict(told)


@pytest.mark.parametrize("open_link, moves, moved", [
    (True, [], True), (False, [], False), (False, [{"email_hash": "x"}], True), (False, [None], True),
    (False, [{"via": "control"}], False), (False, [{"via": "control"}, {}], True)])
def test_an_address_moved_lately_unless_a_superadmin_moved_it(queries, monkeypatch, open_link, moves, moved):
    queries.open = open_link
    monkeypatch.setattr(QuerySet, "__iter__", lambda rows: iter(moves))
    assert email_change_undo.recently_moved(User(pk=7)) is moved


@pytest.mark.parametrize("moved", [True, False])
def test_such_an_account_is_no_source_at_the_start_the_proof_and_the_end(queries, monkeypatch, moved):
    monkeypatch.setattr(account_merge_eligibility, "account_refusal", lambda user: None)
    monkeypatch.setattr(account_merge_eligibility, "converted_record", lambda user: object())
    monkeypatch.setattr(email_change_undo, "recently_moved", lambda user: moved)
    source, survivor = User(pk=7), User(pk=8)
    refusal = account_merge_eligibility.source_refusal(source, survivor)
    assert refusal == (account_merge_eligibility.MERGE_NOT_ALLOWED if moved else None)
    if moved:
        intent = AccountMergeIntent(source=source, survivor=survivor, method="credentials")
        monkeypatch.setattr(account_merge_proofs, "guesses_spent", lambda user: pytest.fail("asked for the proof"))
        failure, _text = account_merge_proofs._check(*_check_arguments(intent))
        assert failure == account_merge_proofs.PROOF_FAILED


def _check_arguments(intent, data=None):
    return intent, data or {}, NOW


@pytest.mark.parametrize("new", [True, False])
@pytest.mark.parametrize("data", [{"password": "p", "otp": "1"}, {"password": "p", "passkey": {"id": "x"}}])
def test_a_password_proof_with_a_new_factor_is_an_ordinary_refusal(monkeypatch, data, new):
    asked = []
    monkeypatch.setattr(account_merge_proofs, "source_refusal", lambda source, survivor: None)
    monkeypatch.setattr(account_merge_proofs, "guesses_spent", lambda source: False)
    monkeypatch.setattr(account_merge_proofs, "_check_credentials", lambda *a: asked.append("code"))
    monkeypatch.setattr("apps.accounts.account_merge_passkey.check_passkey", lambda *a: asked.append("passkey"))
    monkeypatch.setattr(account_merge_proofs, "new_factor", lambda source: new)
    intent = AccountMergeIntent(source=User(pk=7), survivor=User(pk=8), method="credentials")
    failure = account_merge_proofs._check(*_check_arguments(intent, data))
    assert asked == ["passkey" if "passkey" in data else "code"]
    assert failure == ((account_merge_proofs.PROOF_FAILED, "The account details are wrong.") if new else None)


def test_emailed_codes_do_not_ask_how_new_a_factor_is(monkeypatch):
    monkeypatch.setattr(account_merge_proofs, "source_refusal", lambda source, survivor: None)
    monkeypatch.setattr(account_merge_proofs, "guesses_spent", lambda source: False)
    monkeypatch.setattr(account_merge_proofs, "new_factor", lambda source: pytest.fail("asked"))
    monkeypatch.setattr(account_merge_proofs.login_codes, "verify", lambda *a: True)
    intent = AccountMergeIntent(source=User(pk=7), survivor=User(pk=8), method="email_codes")
    assert account_merge_proofs._check(*_check_arguments(intent)) is None


@pytest.mark.parametrize("label", ["accounts.UserMFA", "accounts.WebAuthnCredential", "audit.AuditLog"])
def test_an_authenticator_a_passkey_and_recovery_codes_each_count_as_new(queries, monkeypatch, label):
    monkeypatch.setattr(security_not_me_methods, "open_since", lambda user_id: NOW)
    assert account_merge_authority.new_factor(User(pk=7)) is False
    queries.rows = {label: True}
    assert account_merge_authority.new_factor(User(pk=7)) is True


@pytest.mark.parametrize("since, factor, held", [(NOW, True, True), (NOW, False, False), (None, True, False)])
def test_a_factor_younger_than_an_open_alert_moves_no_authority(queries, monkeypatch, since, factor, held):
    monkeypatch.setattr(security_not_me_methods, "open_since", lambda user_id: since)
    queries.rows = {"accounts.UserMFA": factor}
    intent = AccountMergeIntent(method=AccountMergeIntent.Method.CREDENTIALS)
    assert account_merge_authority.withheld(intent, User(pk=7)) is held


@pytest.fixture
def linked(monkeypatch):
    user = User(pk=7, username="u", merged_into_id=9)
    monkeypatch.setattr(security_not_me, "_payload", lambda token: (4, "nonce"))
    monkeypatch.setattr(security_not_me, "_live",
                        lambda *a, **k: SecurityAlert(pk=4, user=user, kind="email_changed", previous_email="o@x.test"))
    monkeypatch.setattr(QuerySet, "first", lambda rows: user)
    return user


def test_a_linked_account_is_never_called_secured(linked, monkeypatch):
    written = []
    monkeypatch.setattr("apps.accounts.audit_events.record_auth_event",
                        lambda actor, action, **kw: written.append((actor, action, kw["meta"]["linked_elsewhere"])))
    assert security_not_me.preview("t") == {"preview": True, "linked_elsewhere": True} and written == []
    answer = security_not_me.use("t", None)
    assert answer["linked_elsewhere"] is True and answer["signed_out"] is False
    assert answer["password_reset_requested"] is False and answer["mfa_reset"]["superadmin"] is True
    assert written == [(None, "auth.not_me_used", True)]

    from apps.accounts.views_security_alerts import NotMeResultSerializer
    assert set(NotMeResultSerializer(answer).data) == set(answer)


def test_an_account_waiting_for_deletion_gets_no_sign_in_link(monkeypatch, linked):
    linked.merged_into_id, linked.deletion_requested_at = None, NOW
    monkeypatch.setattr(email_change_undo, "undo_link", lambda row, **_more: row)
    monkeypatch.setattr("apps.accounts.email_change.can_return", lambda user, undo: True)
    monkeypatch.setattr(security_not_me, "plan", lambda *a, **k: {"passkeys": [], "providers": []})
    monkeypatch.setattr(security_not_me.security_sign_in_link, "needed", lambda user, found: True)
    monkeypatch.setattr("apps.accounts.principal_guards.is_anonymous_requester", lambda user: False)
    monkeypatch.setattr("apps.accounts.account_restore.is_anonymous_requester", lambda user: False)
    answer = security_not_me.preview("t")
    assert answer["deletion_pending"] is True and answer["sign_in_link"] is False and answer["email_restored"] is True
    linked.deletion_requested_at = None
    assert security_not_me.preview("t")["sign_in_link"] is True


@pytest.mark.parametrize("phone, needed, links", [("", True, 1), ("+15551230001", True, 0), ("", False, 0)])
def test_a_restored_account_without_a_way_in_gets_a_sign_in_link(queries, monkeypatch, phone, needed, links):
    from apps.accounts import account_restore_email, security_sign_in_link

    made = []
    monkeypatch.setattr(security_sign_in_link, "needed", lambda user, found: needed)
    monkeypatch.setattr(security_sign_in_link, "create", lambda user, *_rest, **_more: made.append(user.pk) or "raw")
    monkeypatch.setattr(account_restore_email.transaction, "on_commit", lambda run, robust: None)
    account_restore_email._way_in(User(pk=7, phone_e164=phone))
    assert len(made) == links


def test_every_browser_ends_with_the_sessions(queries, monkeypatch):
    monkeypatch.setattr(security_not_me_links.transaction, "atomic", nullcontext)
    monkeypatch.setattr(QuerySet, "values_list", lambda rows, *a, **k: [1])  # one live row each, ended one by one
    assert security_not_me_links.end_browsers(User(pk=7), NOW) == 2
    assert [label for label, _values in queries.updated] == [label for label, _also in security_not_me_links.BROWSERS]
    assert all(values["revoked_at"] for _label, values in queries.updated)
    source = Path(__file__).resolve().parents[2] / "apps/accounts/credential_revocation_helpers.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    revoke = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "revoke_authentication")
    assert "end_browsers" in {n.id for n in ast.walk(revoke) if isinstance(n, ast.Name)}


@pytest.mark.parametrize("stopped", [True, False])
@pytest.mark.parametrize("kind", ["password_changed", "mfa_changed"])
@pytest.mark.parametrize("suffix", ["txt", "html"])
def test_the_mail_about_the_change_says_that_browsers_stopped(kind, suffix, stopped):
    from django.template.loader import render_to_string

    alert = SecurityAlert(pk=4, kind=kind, sent_at=NOW)
    body = render_to_string(f"email/security_{kind}.{suffix}", {
        "user": User(pk=7, username="u"), "alert": alert, "link": "https://x.test", "browsers_stopped": stopped})
    assert ("Browser notifications were switched off in every browser." in body) is stopped


def test_each_event_ends_what_its_row_says():
    for event in kinds.EVENTS:
        assert kinds.at("notifications.BrowserAlertSubscription", event)[0] is True
        ends, why = kinds.at("events.PersonalCalendarFeed", event)
        assert ends is False and "silent" in why
        assert kinds.at("accounts.UserMFA", event)[0] is (event == kinds.TWO_STEP)
        assert all(kinds.at(label, event)[1] for label in kinds.KINDS)


def test_only_open_invitations_sent_since_then_are_taken_back():
    sql = str(security_not_me_links._invitations(User(pk=7), NOW - timedelta(days=1)).query)
    for part in ('"created_by_id" = 7', '"created_at" >=', '"accepted_at" IS NULL', '"revoked_at" IS NULL'):
        assert part in sql
