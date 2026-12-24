"""screens-07 r2 F1 and F2, database-free: the e-mailed guardian link and an unchanged guardian account."""
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import unquote

import pytest

from apps.admin_api import views_community_minors
from apps.makerspaces import guardian_link, minors, platform
from apps.makerspaces.community_policy import CommunityError

SAVED = datetime(2026, 12, 24, 9, 30, 0, 123456, tzinfo=UTC)
SPACE = SimpleNamespace(pk=1, name="Rivera Lab")


class _Profile(SimpleNamespace):
    @property
    def guardian_user_id(self):
        return self.guardian_user.pk if self.guardian_user else None

    def save(self, update_fields):
        assert set(update_fields) <= {"guardian_user", "updated_at"} and "updated_at" in update_fields
        self.updated_at += timedelta(seconds=1)


def _account(pk=5, email="Pat@Example.org", verified=True):
    return SimpleNamespace(pk=pk, email=email, email_verified_at=SAVED if verified else None)


@pytest.fixture
def world(monkeypatch):
    state = SimpleNamespace(audited=[], sent=[], minors=set(), consent=None, status="sent")
    state.profile = _Profile(pk=6, user_id=40, makerspace=SPACE, guardian_user=None, guardian_email="pat@example.org",
                             cleared_at=None, updated_at=SAVED)

    def rows(**wanted):
        match = wanted["pk"] == state.profile.pk and wanted["makerspace"] is SPACE and state.profile.cleared_at is None
        return SimpleNamespace(first=lambda: state.profile if match else None)

    def dispatch(**mail):
        state.sent.append(mail)
        return SimpleNamespace(status=state.status)

    monkeypatch.setattr(guardian_link, "MinorProfile", SimpleNamespace(
        objects=SimpleNamespace(select_for_update=lambda: SimpleNamespace(filter=rows, get=lambda **wanted: rows(**wanted).first()))))
    monkeypatch.setattr(guardian_link, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(guardian_link, "lock_makerspace", lambda *args, **kw: None)
    monkeypatch.setattr(guardian_link, "policy_for", lambda space: None)
    monkeypatch.setattr(guardian_link.audit, "record", lambda actor, action, **kw: state.audited.append((actor.pk, action)))
    monkeypatch.setattr(minors, "_write_gate", lambda space: None)
    monkeypatch.setattr(minors, "profile_for", lambda space, user: user.pk)
    monkeypatch.setattr(minors, "is_minor", lambda pk, policy: pk in state.minors)
    monkeypatch.setattr(minors, "current_consent", lambda profile: state.consent)
    monkeypatch.setattr(platform, "member_area_url", lambda space: "https://lab.example.org/member")
    monkeypatch.setattr("config.locale_resolution.override_for", lambda user=None, makerspace=None: nullcontext())
    monkeypatch.setattr("apps.integrations.dispatch_outbox.dispatch_email", dispatch)
    return state


def _refused(user, token):
    with pytest.raises(CommunityError) as refused:
        guardian_link.claim(user, SPACE, token)
    return refused.value.error_code


def test_the_guardian_with_the_verified_address_is_connected_once(world):
    token = guardian_link.make_token(world.profile)
    pat = _account()
    guardian_link.claim(pat, SPACE, token)
    assert world.profile.guardian_user is pat
    assert world.audited == [(5, "membership.minor_guardian_linked")]
    guardian_link.claim(pat, SPACE, token)  # a double press changes nothing
    assert len(world.audited) == 1
    assert _refused(_account(8), token) == "guardian_link_invalid"
    world.profile.guardian_user = None  # removed by staff: the used link does not bring them back
    assert _refused(pat, token) == "guardian_link_invalid"


@pytest.mark.parametrize("user", [_account(email="other@example.org"), _account(verified=False), _account(email="")],
                         ids=["other-address", "unverified", "no-address"])
def test_a_forwarded_link_connects_nobody_else(world, user):
    assert _refused(user, guardian_link.make_token(world.profile)) == "guardian_link_other_email"
    assert world.profile.guardian_user is None and world.audited == []


def test_a_minor_never_becomes_the_guardian(world):
    token = guardian_link.make_token(world.profile)
    assert _refused(_account(40), token) == "guardian_is_minor"  # the minor's own account
    world.minors = {5}
    assert _refused(_account(), token) == "guardian_is_minor"


def test_a_later_change_another_space_age_and_tampering_end_the_link(world, monkeypatch):
    token = guardian_link.make_token(world.profile)
    assert _refused(_account(), token[:-2] + "xx") == "guardian_link_invalid"
    with pytest.raises(CommunityError):
        guardian_link.claim(_account(), SimpleNamespace(pk=2, name="Other"), token)
    monkeypatch.setattr(guardian_link, "MAX_AGE", -1)
    assert _refused(_account(), token) == "guardian_link_invalid"
    monkeypatch.setattr(guardian_link, "MAX_AGE", 3600)
    world.profile.updated_at += timedelta(seconds=1)
    assert _refused(_account(), token) == "guardian_link_invalid"


def test_the_mail_goes_to_the_recorded_address_and_its_link_works(world):
    assert guardian_link.send_link(world.profile) is True
    mail = world.sent[0]
    assert mail["to_email"] == "pat@example.org" and mail["persist_body"] is False
    token = unquote(mail["text_body"].split("#guardian=")[1].split()[0])
    guardian_link.claim(_account(), SPACE, token)
    assert world.profile.guardian_user_id == 5


@pytest.mark.parametrize("change", [{"guardian_user": _account()}, {"guardian_email": ""}, {"cleared_at": SAVED}])
def test_no_mail_when_there_is_nobody_to_ask(world, change):
    for name, value in change.items():
        setattr(world.profile, name, value)
    assert guardian_link.send_link(world.profile) is False and world.sent == []


def test_a_standing_consent_or_a_refused_mail_reports_no_link(world):
    world.status = "skipped"
    assert guardian_link.send_link(world.profile) is False
    world.consent = object()
    world.status = "sent"
    assert guardian_link.send_link(world.profile) is False and len(world.sent) == 1


def test_a_failing_mail_never_undoes_the_saved_record(world, monkeypatch):
    def boom(**mail):
        raise RuntimeError("smtp")
    monkeypatch.setattr("apps.integrations.dispatch_outbox.dispatch_email", boom)
    assert guardian_link.send_link(world.profile) is False


def test_the_guardian_on_record_is_kept_without_a_lookup(monkeypatch):
    """F2: a linked guardian who left the space made a phone correction answer 404."""
    from rest_framework.exceptions import NotFound
    child, guardian, saved = SimpleNamespace(pk=40), SimpleNamespace(pk=5), {}

    def person(actor, space, user_id=None, email=None):
        if user_id == 5:
            raise NotFound("No account matches that person.")
        return child

    monkeypatch.setattr(views_community_minors, "staff_space", lambda *args: SPACE)
    monkeypatch.setattr(views_community_minors, "_person", person)
    monkeypatch.setattr(minors, "profile_for", lambda space, user: SimpleNamespace(guardian_user_id=5, guardian_user=guardian))
    monkeypatch.setattr(minors, "record_minor", lambda actor, space, user, **values: saved.update(values))
    monkeypatch.setattr(views_community_minors, "with_guardian_accounts", lambda viewer, space, rows: [{} for _ in rows])
    monkeypatch.setattr(guardian_link, "send_link", lambda profile: False)
    request = SimpleNamespace(user=SimpleNamespace(pk=9), data={"user_id": 40, "guardian_user_id": 5, "guardian_phone": "555"})
    response = views_community_minors.MinorProfileListView().post(request, 1)
    assert response.status_code == 201
    assert saved["guardian_user"] is guardian and saved["guardian_phone"] == "555"
    request.data = {"user_id": 40, "guardian_user_id": 5}
    monkeypatch.setattr(minors, "profile_for", lambda space, user: None)
    with pytest.raises(NotFound):  # a NEW guardian is still looked up inside the staff member's reach
        views_community_minors.MinorProfileListView().post(request, 1)


# screens-07 r3 F3
def _resends(monkeypatch, count):
    monkeypatch.setattr("apps.audit.models.AuditLog.objects", SimpleNamespace(
        filter=lambda **kw: SimpleNamespace(count=lambda: count)))


def test_sending_the_link_again_ends_the_old_one(world, monkeypatch):
    _resends(monkeypatch, 0)
    old = guardian_link.make_token(world.profile)
    profile, sent = guardian_link.resend(_account(pk=9), SPACE, 6)
    assert sent is True and len(world.sent) == 1 and world.audited == [(9, "membership.minor_guardian_link_resent")]
    with pytest.raises(CommunityError) as refused:
        guardian_link.claim(_account(), SPACE, old)
    assert refused.value.error_code == "guardian_link_invalid"
    fresh = unquote(world.sent[0]["text_body"].split("#guardian=")[1].split()[0])
    assert guardian_link.claim(_account(), SPACE, fresh).guardian_user_id == 5


@pytest.mark.parametrize("why", ["connected", "no-email", "consent", "cleared", "limit"])
def test_no_link_is_sent_again_when_none_is_needed_or_too_often(world, monkeypatch, why):
    _resends(monkeypatch, 5 if why == "limit" else 0)
    if why == "connected":
        world.profile.guardian_user = _account()
    elif why == "no-email":
        world.profile.guardian_email = ""
    elif why == "consent":
        world.consent = object()
    elif why == "cleared":
        monkeypatch.setattr(guardian_link, "MinorProfile", SimpleNamespace(objects=SimpleNamespace(
            select_for_update=lambda: SimpleNamespace(get=lambda **kw: world.profile))))
        world.profile.cleared_at = SAVED
    with pytest.raises(CommunityError) as refused:
        guardian_link.resend(_account(pk=9), SPACE, 6)
    assert refused.value.error_code == ("guardian_link_limit" if why == "limit" else "guardian_link_not_needed")
    assert world.sent == [] and world.audited == []
