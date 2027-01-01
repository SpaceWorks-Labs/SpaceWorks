"""screens-07 r2 F1 and F2, database-free: the e-mailed guardian link and an unchanged guardian account."""
from unittest.mock import create_autospec
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import unquote

import pytest

from apps.admin_api import views_community_minors
from apps.makerspaces import guardian_change, guardian_link, minors, platform
from apps.makerspaces.community_policy import CommunityError
from apps.makerspaces.guardian_change import AlreadyRecorded

SAVED = datetime(2026, 12, 24, 9, 30, 0, 123456, tzinfo=UTC)
SPACE = SimpleNamespace(pk=1, name="Rivera Lab")


class _Profile(SimpleNamespace):
    @property
    def guardian_user_id(self):
        return self.guardian_user.pk if self.guardian_user else None

    def save(self, update_fields=("guardian_user", "updated_at")):
        assert set(update_fields) <= {"guardian_user", "updated_at"} and "updated_at" in update_fields
        self.updated_at += timedelta(seconds=1)


def _account(pk=5, email="Pat@Example.org", verified=True):
    return SimpleNamespace(pk=pk, email=email, email_verified_at=SAVED if verified else None)


class _Rows(list):
    """The few queryset calls the link makes, over the audit rows a test wrote."""
    def exclude(self, pk__in):
        return _Rows(row for row in self if row.pk not in pk__in)

    def exists(self):
        return bool(self)

    def order_by(self, name):
        return _Rows(sorted(self, key=lambda row: row.pk, reverse=name.startswith("-")))

    def values_list(self, *names, flat=False):
        return _Rows(getattr(row, names[0]) if flat else tuple(getattr(row, name) for name in names) for row in self)

    def first(self):
        return self[0] if self else None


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
        objects=SimpleNamespace(select_for_update=lambda: SimpleNamespace(filter=rows, get=lambda **wanted: rows(**wanted).first()),
                                filter=lambda makerspace, pk__in: [row for row in state.others if row.pk in pk__in])))
    state.log, state.people = [], []

    state.now = SAVED
    monkeypatch.setattr(guardian_link, "timezone", SimpleNamespace(now=lambda: state.now))

    def record(actor, action, meta=None, **kw):
        state.audited.append((actor.pk, action))
        state.log.append(SimpleNamespace(pk=len(state.log) + 1, action=action, target_id=str(kw["target"].pk),
                                         actor_id=actor.pk, meta=meta or {}, created_at=state.now))

    def logged(action__in, target_id=None, target_id__in=None, created_at__gt=None, **kw):
        wanted = target_id__in if target_id__in is not None else [target_id] if target_id else None
        return _Rows(row for row in state.log if row.action in action__in and (wanted is None or row.target_id in wanted)
                     and (created_at__gt is None or row.created_at > created_at__gt))

    monkeypatch.setattr("apps.audit.models.AuditLog.objects", SimpleNamespace(filter=logged))
    monkeypatch.setattr("apps.accounts.models.User", SimpleNamespace(_base_manager=SimpleNamespace(
        filter=lambda pk__in=None, merged_into_id__in=(): _Rows(row for row in state.people if (
            row.pk in pk__in if pk__in is not None else row.merged_into_id in merged_into_id__in)))))
    state.others = []
    monkeypatch.setattr(guardian_link, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(guardian_link, "lock_makerspace", create_autospec(guardian_link.lock_makerspace, return_value=None))
    monkeypatch.setattr(guardian_link, "policy_for", lambda space: None)
    monkeypatch.setattr(guardian_link.audit, "record", record)
    monkeypatch.setattr(minors, "_write_gate", lambda space: None)
    monkeypatch.setattr(minors, "profile_for", lambda space, user: user.pk)
    monkeypatch.setattr(minors, "is_minor", lambda pk, policy: pk in state.minors)
    monkeypatch.setattr(minors, "current_consent", lambda profile, *_rest: state.consent)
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
    world.profile.guardian_user = None  # disconnected again: the used link does not bring them back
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
    world.profile.guardian_email = "pat.l@example.org"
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
    monkeypatch.setattr(minors, "profile_for", lambda space, user: SimpleNamespace(
        guardian_user_id=5, guardian_user=guardian, updated_at=SAVED))
    monkeypatch.setattr(guardian_change, "record_version", lambda profile: "read")
    monkeypatch.setattr(minors, "record_minor", lambda actor, space, user, **values: saved.update(values) or SimpleNamespace(guardian_link_due=None))
    monkeypatch.setattr(views_community_minors, "with_guardian_accounts", lambda viewer, space, rows: [{} for _ in rows])
    monkeypatch.setattr(guardian_link, "send_link", lambda profile: False)
    request = SimpleNamespace(user=SimpleNamespace(pk=9), data={
        "user_id": 40, "guardian_user_id": 5, "guardian_phone": "555", "record_version": "read"})
    response = views_community_minors.MinorProfileListView().post(request, 1)
    assert response.status_code == 201
    assert saved["guardian_user"] is guardian and saved["guardian_phone"] == "555" and saved["only_new"] is False
    saved.clear()
    request.data = {"user_id": 40, "guardian_user_id": 5}
    with pytest.raises(AlreadyRecorded):  # r5 F1: a save that does not name the record it changes may only create
        views_community_minors.MinorProfileListView().post(request, 1)
    assert saved == {}
    monkeypatch.setattr(minors, "profile_for", lambda space, user: None)
    with pytest.raises(NotFound):  # a NEW guardian is still looked up inside the staff member's reach
        views_community_minors.MinorProfileListView().post(request, 1)


# screens-07 r3 F3
def _sent(world, count, profile=None):
    for _ in range(count):
        guardian_link.audit.record(_account(pk=9), "membership.minor_guardian_link_sent", target=profile or world.profile)
    world.audited.clear()


def test_sending_the_link_again_ends_the_old_one(world):
    old = guardian_link.make_token(world.profile)
    profile, sent = guardian_link.resend(_account(pk=9), SPACE, 6)
    assert sent is True and len(world.sent) == 1 and world.audited == [(9, "membership.minor_guardian_link_resent")]
    with pytest.raises(CommunityError) as refused:
        guardian_link.claim(_account(), SPACE, old)
    assert refused.value.error_code == "guardian_link_invalid"
    fresh = unquote(world.sent[0]["text_body"].split("#guardian=")[1].split()[0])
    assert guardian_link.claim(_account(), SPACE, fresh).guardian_user_id == 5


@pytest.mark.parametrize("why", ["no-email", "consent", "cleared", "limit"])
def test_no_link_is_sent_again_when_none_is_needed_or_too_often(world, monkeypatch, why):
    _sent(world, 5 if why == "limit" else 0)
    if why == "no-email":
        world.profile.guardian_email = ""
    elif why == "consent":
        world.consent = object()
    elif why == "cleared":
        monkeypatch.setattr(guardian_link, "MinorProfile", SimpleNamespace(objects=SimpleNamespace(
            select_for_update=lambda: SimpleNamespace(get=lambda **kw: world.profile), filter=lambda **kw: [])))
        world.profile.cleared_at = SAVED
    with pytest.raises(CommunityError) as refused:
        guardian_link.resend(_account(pk=9), SPACE, 6)
    assert refused.value.error_code == ("guardian_link_limit" if why == "limit" else "guardian_link_not_needed")
    assert world.sent == [] and world.audited == []


# screens-07 r4 F2 (decision 2313)
def _left(world, pk=5, email="pat@example.org", into=None, own=True):
    world.people.append(SimpleNamespace(pk=pk, email=email, merged_into_id=into))
    guardian_link.audit.record(_account(pk), guardian_link.DISCONNECTED, target=world.profile,
                               meta={"reason_code": "not_the_guardian", "own_address": own})


def test_a_save_and_a_resend_share_the_limit_and_so_do_two_records(world):
    sibling = _Profile(pk=7, guardian_user=None, guardian_email="Pat@example.org")
    world.others = [sibling]
    _sent(world, 2)
    _sent(world, 2, sibling)
    assert guardian_link.due_after_save(_account(pk=9), world.profile) is True
    assert world.audited == [(9, "membership.minor_guardian_link_sent")]
    assert guardian_link.due_after_save(_account(pk=9), world.profile) is False
    sibling.guardian_email = "someone@example.org"  # another address: only this record's own three count
    assert guardian_link.due_after_save(_account(pk=9), world.profile) is True


def test_an_address_whose_owner_said_not_me_is_never_mailed_again(world):
    _left(world)
    assert guardian_link.due_after_save(_account(pk=9), world.profile) is False
    with pytest.raises(CommunityError) as refused:
        guardian_link.resend(_account(pk=9), SPACE, 6)
    assert refused.value.error_code == "guardian_link_refused" and world.sent == []
    world.profile.guardian_email = "pat.l@example.org"
    guardian_link.audit.record(_account(pk=9), "membership.minor_recorded", target=world.profile,
                               meta={"guardian_email_changed": True})
    assert guardian_link.due_after_save(_account(pk=9), world.profile) is True
    world.profile.guardian_email = "pat@example.org"  # and back
    assert guardian_link.refuses(world.profile, world.profile.guardian_email)


def test_the_refusal_follows_a_merge_and_outlives_a_deleted_account(world):
    _left(world, email="", into=8, own=False)
    world.people.append(SimpleNamespace(pk=8, email="Pat@Example.org", merged_into_id=None))
    assert guardian_link.refuses(world.profile, "pat@example.org")
    world.people.clear()  # deleted; the address was not known to be theirs
    assert not guardian_link.refuses(world.profile, "pat@example.org")
    _left(world)
    world.people.clear()
    assert guardian_link.refuses(world.profile, "pat@example.org")


def test_a_phone_correction_keeps_the_link_that_was_sent(world):
    _sent(world, 1)
    token = guardian_link.make_token(world.profile)
    world.profile.save()
    assert guardian_link.claim(_account(), SPACE, token).guardian_user_id == 5


# screens-07 r5 F3: the block and the limit were worked out from present addresses, so changing one lifted them.
def _connected(world, monkeypatch):
    """Pat opened the link at pat@; the person row is what the account looks like now."""
    monkeypatch.setattr(guardian_change, "MinorProfile", SimpleNamespace(objects=SimpleNamespace(
        select_for_update=lambda: SimpleNamespace(filter=lambda **kw: SimpleNamespace(first=lambda: world.profile)))))
    monkeypatch.setattr(guardian_change, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(guardian_change, "lock_makerspace", create_autospec(guardian_change.lock_makerspace, return_value=None))
    monkeypatch.setattr(minors, "_revoke_live", lambda *args, **kw: 0)
    monkeypatch.setattr("apps.makerspaces.notifications_guardian.notify_declined", lambda profile: None)
    guardian_link.claim(_account(), SPACE, guardian_link.make_token(world.profile))
    world.people.append(SimpleNamespace(pk=5, email="pat@example.org", merged_into_id=None))


def _blocked(world):
    world.profile.guardian_email = "pat@example.org"
    return guardian_link.refuses(world.profile, "Pat@example.org") and not guardian_link.due_after_save(_account(pk=9), world.profile)


def test_not_me_blocks_the_linked_address_after_the_account_changed_its_own(world, monkeypatch):
    _connected(world, monkeypatch)
    world.people[0].email = "new@example.org"
    world.profile.guardian_user = _account(email="new@example.org")
    guardian_change.leave(world.profile.guardian_user, SPACE, 6)
    assert _blocked(world) and guardian_link.refuses(world.profile, "new@example.org")


def test_not_me_blocks_the_linked_address_after_a_merge(world, monkeypatch):
    _connected(world, monkeypatch)
    world.people[0].email, world.people[0].merged_into_id = "", 8
    world.people.append(SimpleNamespace(pk=8, email="survivor@example.org", merged_into_id=None))
    world.profile.guardian_user = _account(8, "survivor@example.org")
    guardian_change.leave(world.profile.guardian_user, SPACE, 6)
    assert _blocked(world) and guardian_link.refuses(world.profile, "survivor@example.org")


def test_not_me_outlives_a_deleted_account_and_a_record_made_again(world, monkeypatch):
    _connected(world, monkeypatch)
    guardian_change.leave(world.profile.guardian_user, SPACE, 6)
    world.people.clear()
    for _ in range(2):  # another address, then cleared and recorded again with the first one
        guardian_link.audit.record(_account(pk=9), "membership.minor_recorded", target=world.profile, meta={"guardian_email_changed": True})
    assert _blocked(world)


def test_somebody_elses_link_is_not_blocked_by_a_later_not_me(world, monkeypatch):
    _connected(world, monkeypatch)
    world.people.append(SimpleNamespace(pk=8, email="lee@example.org", merged_into_id=None))
    world.profile.guardian_user = _account(8, "lee@example.org")  # staff named another account meanwhile
    guardian_change.leave(world.profile.guardian_user, SPACE, 6)
    assert not guardian_link.refuses(world.profile, "pat@example.org") and guardian_link.refuses(world.profile, "lee@example.org")


def test_a_changed_record_still_counts_the_mails_it_sent(world):
    sibling = _Profile(pk=7, makerspace=SPACE, guardian_user=None, guardian_email="pat@example.org", cleared_at=None)
    world.others = [sibling]
    for _ in range(5):
        assert guardian_link.due_after_save(_account(pk=9), sibling) is True
    sibling.guardian_email = "someone@example.org"
    assert guardian_link.due_after_save(_account(pk=9), world.profile) is False


def test_no_plain_address_goes_into_the_audit_log(world, monkeypatch):
    guardian_link.due_after_save(_account(pk=9), world.profile)
    _connected(world, monkeypatch)
    guardian_change.leave(world.profile.guardian_user, SPACE, 6)
    assert len(world.log) == 3 and all("digest" in str(row.meta) and "@" not in str(row.meta) for row in world.log)


# screens-07 r6 F2: a connected guardian whose consent expired or was revoked was never asked again.
@pytest.fixture
def ended(world, monkeypatch):
    """Pat's account is connected and the consent of pk 4 has ended; `world.notices` holds the dedup version of each notice."""
    from apps.makerspaces import notifications_guardian as notices
    world.notices, world.terms, world.scheduled = [], SimpleNamespace(version="v1"), True
    monkeypatch.setattr("apps.accounts.principal_guards.is_anonymous_requester", lambda user: False)
    world.can_be_asked = notices.can_be_asked  # the real one: `delivery` below
    monkeypatch.setattr(notices, "can_be_asked", lambda profile: True)
    world.consents = [SimpleNamespace(pk=4)]
    world.profile.guardian_user = _account()
    monkeypatch.setattr(minors, "active_terms", lambda space: world.terms)
    monkeypatch.setattr("apps.makerspaces.models.GuardianConsent", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda profile: _Rows(world.consents))))

    def fanout(version, **kw):
        if version not in world.notices:  # what the dedup key does
            world.notices.append(version)
        return SimpleNamespace(scheduled=world.scheduled)

    monkeypatch.setattr(notices, "fanout", fanout)
    real = getattr(notices.notify_requested, "__wrapped__", notices.notify_requested)
    world.notify = lambda: real(world.profile)
    monkeypatch.setattr(notices, "notify_requested", lambda profile: world.notify())
    return world


def _ask(world):
    return guardian_link.resend(_account(pk=9), SPACE, 6)[1]


def _not_asked(world, code, status):
    before = len(world.audited), len(world.notices)
    with pytest.raises(CommunityError) as refused:
        _ask(world)
    assert (refused.value.error_code, refused.value.status_code) == (code, status)
    assert (len(world.audited), len(world.notices)) == before


def test_a_connected_guardian_is_asked_again_once_per_two_minutes(ended):
    ended.notify()
    assert len(ended.notices) == 1
    assert _ask(ended) is True and len(ended.notices) == 2 and ended.sent == []  # a notice, not a link
    assert ended.audited == [(9, "membership.minor_guardian_asked_again")]
    ended.notify()  # a save afterwards asks nobody again
    assert len(ended.notices) == 2
    ended.now += timedelta(seconds=119)
    _not_asked(ended, "guardian_asked_recently", 429)
    ended.now += timedelta(seconds=2)
    assert _ask(ended) is True and len(ended.notices) == 3


def test_a_consent_that_ended_allows_one_new_notice(ended):
    ended.consents = []
    ended.notify()
    ended.consent = object()
    ended.consents = [SimpleNamespace(pk=5)]
    ended.notify()
    assert len(ended.notices) == 1  # signed: nobody is asked
    ended.consent = None  # it expired
    ended.notify()
    ended.notify()
    assert len(ended.notices) == 2


def test_nobody_is_asked_again_without_a_reason_or_after_not_me(ended):
    ended.consent = object()
    _not_asked(ended, "guardian_link_not_needed", 409)
    ended.consent, ended.terms = None, None
    _not_asked(ended, "guardian_terms_missing", 409)
    ended.terms = SimpleNamespace(version="v1")
    guardian_link.audit.record(_account(), "membership.minor_guardian_disconnected", target=ended.profile,
                               meta={"reason_code": "not_the_guardian", "address_digests": [guardian_link.address_digest("pat@example.org")]})
    _not_asked(ended, "guardian_link_refused", 409)


def test_asking_again_counts_in_the_five_a_day(ended):
    for _ in range(5):
        assert _ask(ended) is True
        ended.now += timedelta(minutes=3)
    _not_asked(ended, "guardian_link_limit", 429)
    ended.now += timedelta(days=1)
    assert _ask(ended) is True


# screens-07 r7 F3
def test_nobody_was_asked_when_no_notice_was_scheduled(ended):
    ended.scheduled = False
    assert _ask(ended) is False


def test_accounts_without_an_address_do_not_share_the_limit(ended):
    ended.profile.guardian_user, ended.profile.guardian_email = _account(email=""), ""
    sibling = _Profile(pk=7, makerspace=SPACE, guardian_user=_account(8, ""), guardian_email="", cleared_at=None)
    ended.others = [sibling]
    for _ in range(5):
        guardian_link.audit.record(_account(pk=9), guardian_link.ASKED, target=sibling,
                                   meta={"address_digest": guardian_link.address_digest("account:8")})
    ended.now += timedelta(minutes=3)
    assert _ask(ended) is True
    assert guardian_link._limit_reached(sibling, "account:8") is True


@pytest.mark.parametrize("merged", [False, True], ids=["same-account", "merged"])
def test_not_me_holds_for_an_account_without_an_address(ended, merged):
    said = _account(email="")
    ended.people.append(SimpleNamespace(pk=5, email="", merged_into_id=8 if merged else None))
    ended.people.append(SimpleNamespace(pk=8, email="", merged_into_id=None))
    guardian_link.audit.record(said, guardian_link.DISCONNECTED, target=ended.profile, meta={"reason_code": "not_the_guardian"})
    ended.profile.guardian_user, ended.profile.guardian_email = _account(8, "") if merged else said, ""
    _not_asked(ended, "guardian_link_refused", 409)
    ended.profile.guardian_user = _account(11, "")  # somebody else
    assert _ask(ended) is True


# screens-07 r8 F1: the real `resolve` and `eligible_owner` of the delivery decide; only their queries are stubbed.
@pytest.fixture
def delivery(ended, monkeypatch):
    from apps.accounts.models_user import User
    from apps.integrations import notification_resolution as rules, recipients_owners
    from apps.integrations.models_contract import NotificationEnvelope
    from apps.makerspaces import notifications_guardian as notices
    from apps.makerspaces.models import Makerspace
    ended.usable, ended.membership = True, SimpleNamespace(status="active", receives_notifications=True)
    ended.on, ended.chosen, ended.tried, ended.undone = {"email", "in_app"}, None, [], []
    guardian = User(pk=5, email="pat@example.org", email_verified_at=SAVED)
    ended.profile.guardian_user = guardian

    def emit(*, makerspace, recipient, revision, source_id, subject, dedup_key, **kw):
        ended.tried.append((makerspace, recipient, source_id, revision, subject))
        return NotificationEnvelope(makerspace=Makerspace(pk=1), recipient=recipient, source_id=str(source_id), revision=revision, **kw)

    for model in (NotificationEnvelope, Makerspace, User):
        monkeypatch.setattr(model, "refresh_from_db", lambda self, **kw: None)
    monkeypatch.setattr(notices, "emit", emit)
    monkeypatch.setattr(notices, "transaction", SimpleNamespace(atomic=nullcontext, set_rollback=ended.undone.append))
    monkeypatch.setattr(notices, "can_be_asked", ended.can_be_asked)
    monkeypatch.setattr(recipients_owners, "owner_accounts", lambda: SimpleNamespace(
        filter=lambda pk: SimpleNamespace(exists=lambda: ended.usable)))
    monkeypatch.setattr(recipients_owners, "owner_membership", lambda space, user_id: ended.membership)
    monkeypatch.setattr("apps.makerspaces.servability.is_servable", lambda space, **_more: True)
    monkeypatch.setattr("apps.integrations.recipients.has_selection", lambda *args: ended.chosen is not None)
    monkeypatch.setattr("apps.integrations.recipients.requester_selected", lambda *args: ended.chosen)
    monkeypatch.setattr("apps.integrations.recipients.feature_available", lambda *args, **kw: True)
    monkeypatch.setattr("apps.integrations.notification_direct_mail.reserved", lambda envelope: False)
    monkeypatch.setattr("apps.integrations.notification_catalog.is_notification_enabled", lambda space, feature, channel: channel in ended.on)
    for name, answer in (("source_eligible", True), ("preference_for", None), ("consented_channels", []), ("personal_enabled", True),
                         ("module_enabled", True), ("feature_enabled", True), ("email_module_blocks", False), ("blocked_reason", ""),
                         ("policy_rows", SimpleNamespace(filter=lambda **kw: _Rows()))):
        monkeypatch.setattr(rules, name, lambda *args, _answer=answer, **kw: _answer)
    monkeypatch.setattr(rules.rbac, "effective_actions", lambda user, space_id: set())
    return ended


@pytest.mark.parametrize("on", [{"email", "in_app"}, {"email"}, {"in_app"}], ids=["both", "e-mail", "inbox"])
def test_a_guardian_the_delivery_reaches_is_asked(delivery, on):
    delivery.on = on
    assert _ask(delivery) is True and len(delivery.notices) == 1
    assert delivery.audited == [(9, "membership.minor_guardian_asked_again")]
    assert [row[1:3] for row in delivery.tried] == [(delivery.profile.guardian_user, 6)] and delivery.undone == [True]


@pytest.mark.parametrize("change", [
    {"usable": False}, {"membership": SimpleNamespace(status="revoked", receives_notifications=True)},
    {"membership": SimpleNamespace(status="active", receives_notifications=False)}, {"on": set()}, {"chosen": False},
], ids=["account-suspended", "membership-ended", "notices-off", "no-mail-and-no-inbox", "space-does-not-tell-the-person"])
def test_nobody_is_said_to_be_asked_when_no_message_can_arrive(delivery, change):
    vars(delivery).update(change)
    assert _ask(delivery) is False and delivery.audited == [] and delivery.notices == []
    assert delivery.undone == [True]  # the trial envelope never stays


def test_a_fault_in_the_check_never_breaks_the_page(delivery, monkeypatch):
    def broken(**kw):
        raise RuntimeError("database")
    monkeypatch.setattr("apps.makerspaces.notifications_guardian.emit", broken)
    assert _ask(delivery) is False and delivery.audited == []
