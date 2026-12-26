"""Decision 2307 without a database: the plain notices, and what a change in ``/control/`` does."""

from types import SimpleNamespace

import pytest

from apps.accounts import email_change_mail, email_change_undo
from apps.accounts.models import User


@pytest.fixture
def mails(monkeypatch):
    sent = []
    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", lambda **kw: sent.append(kw))
    return sent


@pytest.mark.parametrize("what", sorted(email_change_mail.NOTICES))
def test_a_notice_carries_no_link_and_goes_to_the_address_given(mails, what):
    email_change_mail.notice(User(pk=7, username="u", email="now@example.test"), "left@example.test", what)
    (mail,) = mails
    assert mail["to_email"] == "left@example.test" and mail["event"] == "security_email_notice"
    assert mail["persist_body"] is False and mail["makerspace"] is None
    assert "token=" not in mail["text_body"] + mail["html_body"] and "http" not in mail["text_body"]
    if what == email_change_mail.DELETION:  # the way back is the earlier mail
        assert "about to be deleted" in mail["subject"] and "earlier e-mail" in mail["text_body"]
        assert "about to be deleted" in mail["html_body"]
    elif what == email_change_mail.DELETION_OWN:
        assert "about to be deleted" in mail["subject"] and '"Forgot password?"' in mail["text_body"]
        assert "restores the account" in mail["text_body"] and "restores the account" in mail["html_body"]
    else:
        assert "contact the platform administrator" in mail["text_body"] and "was changed" in mail["subject"]
    assert "now@example.test" not in mail["text_body"] + mail["html_body"]


REMOVED = {"phone": False, "providers": ["google"], "authenticator": False, "passkeys": 1,
           "recovery_codes": False, "calendar_links": 0, "browser_alerts": 0, "staff_invitations": 0, "staff_roles": 0,
           "sign_in_link": False}
PAGE = ("page", "Check this account's phone number, sign-in providers and two-step sign-in too: changing the address "
                "leaves them as they are.")


def _control(monkeypatch, *, own=False, proven=True, walk_in=False, undo=None):
    from django.utils import timezone

    steps = []

    def revoke(user, *, reason, actor):
        steps.append(("revoked", reason, actor.pk))
        user.credential_generation += 1
        return {"browser_alerts": 2}

    monkeypatch.setattr("apps.accounts.credential_revocation.revoke_sessions_only", revoke)
    monkeypatch.setattr("apps.accounts.device_memory.lookup", lambda request, user: "device")
    monkeypatch.setattr("apps.accounts.device_memory.restore", lambda device: steps.append(("device", device)))
    monkeypatch.setattr(email_change_undo, "_open",
                        lambda user: SimpleNamespace(update=lambda **kw: steps.append(("ended", user.pk))))
    monkeypatch.setattr(email_change_undo.audit_events, "record_auth_event",
                        lambda actor, action, **kw: steps.append(("audit", action, kw["meta"]["via"])))
    monkeypatch.setattr(email_change_undo, "tell",
                        lambda user, address, what: address and steps.append(("mail", address, what)))
    monkeypatch.setattr("apps.accounts.security_alerts.email_moved", lambda user: steps.append(("media", user.pk)))
    request = SimpleNamespace(user=SimpleNamespace(pk=7 if own else 1), session={"credential_generation": 3})
    user = User(pk=7, username="u", email="new@example.test", credential_generation=3, is_walk_in=walk_in)
    monkeypatch.setattr(email_change_undo, "_link_of", lambda user, address: undo)
    monkeypatch.setattr(email_change_undo, "_use_in_control", lambda user, link: steps.append(("used", link)) or REMOVED)
    monkeypatch.setattr("apps.accounts.credential_revocation.revoke_all_credentials", revoke)
    monkeypatch.setattr(email_change_undo.messages, "warning", lambda request, text: steps.append(("page", text)))
    before = SimpleNamespace(email="old@example.test", email_verified_at=timezone.now() if proven else None)
    email_change_undo.changed_in_control(request, user, before)
    return steps, request.session["credential_generation"]


def test_a_change_in_control_ends_links_and_sessions_and_tells_both_addresses(monkeypatch):
    steps, generation = _control(monkeypatch)
    assert steps == [("revoked", "account.email_changed", 1), ("ended", 7), ("audit", "auth.email_changed", "control"),
                     ("device", None), ("mail", "old@example.test", "control_old"),
                     ("mail", "new@example.test", "control_new"), ("media", 7), PAGE]
    assert generation == 3


def test_the_superadmins_own_browser_stays_signed_in(monkeypatch):
    steps, generation = _control(monkeypatch, own=True)
    assert ("device", "device") in steps and generation == 4


def test_setting_the_old_address_back_uses_its_undo_link_before_the_alerts_end(monkeypatch):
    steps, _generation = _control(monkeypatch, undo="link")
    assert steps.index(("used", "link")) < steps.index(("ended", 7))
    (page,) = [s[1] for s in steps if s[0] == "page"]
    assert "Removed: new passkeys, browser notifications, google." in page and "Ask the person to reset it" in page
    # Never on the superadmin's own row: it would end the password they are working with.
    assert not [s for s in _control(monkeypatch, undo="link", own=True)[0] if s[0] == "used"]


def test_an_unproven_old_address_gets_a_plain_notice_and_a_walk_ins_contact_none(monkeypatch):
    assert [s[1:] for s in _control(monkeypatch, proven=False)[0] if s[0] == "mail"] == [
        ("old@example.test", "unproven"), ("new@example.test", "control_new")]
    assert not [s for s in _control(monkeypatch, walk_in=True)[0] if s[0] == "mail"]


@pytest.mark.parametrize("address, told", [("new@example.test", 1), ("NEW@example.test ", 0), ("old@example.test", 1)])
def test_the_admin_form_reports_only_a_real_change(monkeypatch, address, told):
    from apps.accounts import admin_staff_lifecycle as lifecycle

    seen = []
    locked = User(pk=7, username="u", email="new@example.test" if not told else "was@example.test")
    monkeypatch.setattr("apps.accounts.authority_notice_signals.lock_access_user", lambda pk, no_key: locked)
    monkeypatch.setattr("apps.accounts.email_change_undo.changed_in_control",
                        lambda request, user, before: seen.append((user.email, before.email)))

    class Base:
        def save_model(self, request, obj, form, change):
            pass

        def get_readonly_fields(self, request, obj=None):
            return ()

    class Admin(lifecycle.StaffLifecycleAdminMixin, Base):
        pass

    obj = User(pk=7, username="u", email=address)
    Admin.save_model.__wrapped__(Admin(), None, obj, None, True)
    assert len(seen) == told


def test_an_older_alert_stands_for_the_first_undo_link_after_it():
    from apps.accounts.models import SecurityAlert

    own = SecurityAlert(pk=4, user=User(pk=7), previous_email="old@example.test")
    assert email_change_undo.undo_link(own) is own
    platform = SecurityAlert(pk=4, user=User(pk=7, account_kind="platform"), previous_email="old@example.test")
    assert email_change_undo.undo_link(platform) is None


def test_only_an_open_undo_link_made_after_the_alert_counts(monkeypatch):
    from apps.accounts.models import SecurityAlert

    queries = []
    monkeypatch.setattr("django.db.models.query.QuerySet.first", lambda rows: queries.append(str(rows.query)))
    email_change_undo.undo_link(SecurityAlert(pk=41, user=User(pk=7), previous_email=""))
    (query,) = queries
    where = query.split("WHERE", 1)[1]
    assert '"id" > 41' in where and '"used_at" IS NULL' in where and '"expires_at" >' in where
    assert where.rstrip().endswith('"id" ASC')


@pytest.mark.parametrize("now_at, proven, told", [
    ("new@example.test", True, [("new@example.test", "undone")]), ("new@example.test", False, [("", "undone")]),
    ("old@example.test", True, [])])
def test_an_undo_tells_only_the_proven_address_it_removes(monkeypatch, now_at, proven, told):
    from django.utils import timezone

    from apps.accounts import email_change

    seen = []
    monkeypatch.setattr(email_change, "_take", lambda user, address, now: True)
    monkeypatch.setattr(email_change.audit_events, "record_auth_event", lambda *a, **kw: None)
    monkeypatch.setattr(email_change_undo, "tell", lambda user, address, what: seen.append((address, what)))
    monkeypatch.setattr(email_change.security_alerts, "email_moved", lambda user: None)
    user = User(pk=7, username="u", email=now_at, email_verified_at=timezone.now() if proven else None)
    assert email_change.restore(user, SimpleNamespace(previous_email="old@example.test")) is True
    assert seen == told


def test_a_changed_address_reaches_the_other_media_as_a_changed_way_in():
    from apps.accounts.login_security_contract import ALERT_EMAIL_CHANGED, ALERT_LOCKOUT, ALERT_PASSWORD_CHANGED
    from apps.integrations import security_purpose

    assert security_purpose.alert_event(ALERT_EMAIL_CHANGED) == "security_mfa_changed"
    assert security_purpose.alert_event(ALERT_EMAIL_CHANGED) in security_purpose.ALERT_EVENTS
    assert security_purpose.alert_event(ALERT_PASSWORD_CHANGED) == "security_password_changed"
    assert security_purpose.alert_event(ALERT_LOCKOUT) not in security_purpose.ALERT_EVENTS


@pytest.mark.parametrize("confirmed, staff, blocks", [(True, False, True), (False, True, True), (False, False, False)])
def test_only_a_confirmed_or_staff_holder_keeps_an_address(monkeypatch, confirmed, staff, blocks):
    from django.utils import timezone

    from apps.accounts import email_change

    monkeypatch.setattr(email_change, "_abandoned", lambda holder, now: False)
    monkeypatch.setattr(email_change, "has_elevated_authority", lambda holder: staff)
    holder = User(pk=9, email="old@example.test", email_verified_at=timezone.now() if confirmed else None)
    monkeypatch.setattr(email_change, "_holder", lambda user, address: holder)
    assert email_change._blocks(holder, timezone.now()) is blocks
    user = User(pk=7, username="u", email="new@example.test")
    assert email_change.can_return(user, SimpleNamespace(previous_email="old@example.test")) is not blocks


@pytest.mark.parametrize("now_at, gives_up", [("moved@example.test", False), ("OLD@example.test", True)])
def test_a_holder_that_left_the_address_while_its_row_was_locked_is_no_holder(monkeypatch, now_at, gives_up):
    from contextlib import nullcontext

    from django.utils import timezone

    from apps.accounts import email_change

    seen, saved = User(pk=9, email="old@example.test"), []
    locked = User(pk=9, email=now_at, email_verified_at=None if gives_up else timezone.now())
    rows = SimpleNamespace(select_for_update=lambda: SimpleNamespace(get=lambda pk: locked),
                           filter=lambda **kw: SimpleNamespace(update=lambda **values: 1))
    given_up = []
    monkeypatch.setattr(email_change, "User", SimpleNamespace(objects=rows))
    monkeypatch.setattr(email_change, "_holder", lambda user, address: seen)
    monkeypatch.setattr(email_change, "_abandoned", lambda holder, now: False)
    monkeypatch.setattr(email_change, "has_elevated_authority", lambda holder: False)
    monkeypatch.setattr(email_change, "_give_up_address", lambda holder, now: given_up.append(holder.pk))
    monkeypatch.setattr(email_change.transaction, "atomic", nullcontext)
    user = SimpleNamespace(pk=7, email="new@example.test", save=lambda **kw: saved.append(kw))
    assert email_change._take(user, "old@example.test", timezone.now()) is True
    assert saved and given_up == ([9] if gives_up else [])


def test_a_sign_in_link_can_go_to_the_address_just_proved(mails, monkeypatch):
    from apps.accounts import security_sign_in_link

    monkeypatch.setattr("apps.integrations.transient_mail.accepted", lambda log: True)
    monkeypatch.setattr(security_sign_in_link, "_by_secret", lambda raw: None, raising=False)
    monkeypatch.setattr(security_sign_in_link.audit_events, "record_auth_event", lambda *a, **kw: None)
    user = User(pk=7, username="u", email="")
    assert security_sign_in_link.send(user, "raw", to="old@example.test") is True
    assert security_sign_in_link.send(User(pk=7, username="u", email="mine@example.test"), "raw") is True
    assert [mail["to_email"] for mail in mails] == ["old@example.test", "mine@example.test"]


def test_the_link_locks_merges_then_spaces_then_invitations(monkeypatch):
    """A deletion locks the space before the account; the link has to take the space before the account too."""
    from django.db.models.query import QuerySet

    from apps.accounts import security_not_me_links

    steps = []

    def fetch(rows):
        if rows._result_cache is None:
            steps.append((rows.model.__name__, "locked" if rows.query.select_for_update else "read"))
            rows._result_cache = [4, 3, 4]

    monkeypatch.setattr(QuerySet, "_fetch_all", fetch)
    monkeypatch.setattr("apps.core.lock_order.lock_makerspaces", lambda ids, **how: steps.append((sorted(ids), how)))
    security_not_me_links.lock_first(User(pk=7))
    assert steps == [("AccountMergeIntent", "locked"), ("StaffInvitation", "read"),
                     ([3, 4], {"role": "lock_only", "pii_tenants": ()}), ("StaffInvitation", "locked")]
