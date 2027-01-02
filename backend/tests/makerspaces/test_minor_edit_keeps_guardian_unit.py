"""screens-07 F1 (decision 2206), database-free: correcting a minor's record never drops the guardian or the consent."""
from unittest.mock import create_autospec
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.makerspaces import guardian_change, guardian_link, minors, notifications_guardian
from apps.makerspaces.serializers_community import MinorRecordInputSerializer


SAVED = datetime(2026, 12, 24, 9, 30, 0, 123456, tzinfo=UTC)


def _account(pk, name, email="ada@example.org"):
    return SimpleNamespace(pk=pk, display_name=name, get_full_name=lambda: "", username=f"user-{pk}", email=email)


class _Profile(SimpleNamespace):
    @property
    def guardian_user_id(self):
        return self.guardian_user.pk if self.guardian_user else None

    def save(self, **kwargs):
        self.saved = True


def _profile(**changes):
    return _Profile(**{"guardian_user": None, "guardian_name": "Pat Young", "guardian_email": "pat@example.org",
                       "guardian_phone": "+1 555 0100", "date_of_birth": "2015-03-01", "declared_under_age": False,
                       "cleared_at": None, "recorded_by": None, "updated_at": SAVED, "makerspace": SimpleNamespace(pk=1), **changes})


@pytest.fixture
def world(monkeypatch):
    """`record_minor` over one stored profile; `revoked` and `audited` collect the side effects."""
    state = SimpleNamespace(profile=_profile(), revoked=[], audited=[], signed=[], metas=[])
    rows = SimpleNamespace(filter=lambda **kw: SimpleNamespace(first=lambda: state.profile))
    monkeypatch.setattr(minors, "MinorProfile", SimpleNamespace(
        objects=SimpleNamespace(select_for_update=lambda: rows)))
    monkeypatch.setattr(minors, "GuardianConsent", SimpleNamespace(objects=SimpleNamespace(
        select_for_update=lambda: SimpleNamespace(filter=lambda **kw: state.signed.append(kw) or [
            SimpleNamespace(revoked_at=None, revoked_by=None, save=lambda **kw: state.revoked.append(1))]))))
    monkeypatch.setattr(minors, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(minors, "lock_makerspace", create_autospec(minors.lock_makerspace, return_value=None))
    monkeypatch.setattr(minors, "_write_gate", lambda *args: None)
    monkeypatch.setattr(minors, "policy_for", lambda space: SimpleNamespace(adult_age=18))
    monkeypatch.setattr(minors, "_local_today", lambda space: minors.date(2026, 12, 23))
    monkeypatch.setattr(minors.audit, "record", lambda actor, action, **kw: state.audited.append(action) or state.metas.append(kw.get("meta")))
    monkeypatch.setattr(notifications_guardian, "notify_requested", lambda profile: None)
    monkeypatch.setattr(notifications_guardian, "transaction", SimpleNamespace(  # the guardian mail waits for a commit
        atomic=nullcontext, on_commit=lambda call, robust: None))
    monkeypatch.setattr(guardian_link, "connected_addresses", lambda profile: ["digest"])
    state.signer = "Ida Signer"  # who signed the consent on file, until a save ends it
    monkeypatch.setattr(minors, "signed_by", lambda profile: None if state.revoked else state.signer)
    state.consent_pk = 27
    monkeypatch.setattr(minors, "current_consent", lambda profile, *_rest: None if state.revoked or state.signer is None
                        else SimpleNamespace(pk=state.consent_pk))
    state.mailed = []
    monkeypatch.setattr(minors, "due_after_save", lambda actor, profile: not state.mailed.append(profile.guardian_email))
    state.save = lambda **values: minors.record_minor(SimpleNamespace(pk=9), SimpleNamespace(pk=1), SimpleNamespace(pk=40), **values)
    state.guardian = lambda: (state.profile.guardian_user_id, state.profile.guardian_name,
                              state.profile.guardian_email, state.profile.guardian_phone)
    return state


KEPT = (None, "Pat Young", "pat@example.org", "+1 555 0100")


@pytest.mark.parametrize("guardian", [{}, {"guardian_name": "", "guardian_email": "", "guardian_phone": ""}],
                         ids=["not-sent", "sent-blank"])
def test_a_new_birth_date_keeps_the_guardian_and_the_consent(world, guardian):
    world.save(date_of_birth="2014-03-01", **guardian)
    assert world.profile.date_of_birth == "2014-03-01"
    assert world.guardian() == KEPT
    assert world.revoked == [] and world.audited == ["membership.minor_recorded"]


@pytest.mark.parametrize("sent", [{}, {"guardian_name": ""}, {"guardian_name": "ada account"}])
def test_a_linked_guardian_account_survives_an_edit(world, sent):
    world.profile = _profile(guardian_user=_account(5, "Ada Account"), guardian_name="", guardian_email="", guardian_phone="")
    world.save(date_of_birth="2014-03-01", **sent)
    assert world.profile.guardian_user_id == 5 and world.revoked == []


def test_a_guardian_edit_keeps_the_birth_date(world):
    world.save(guardian_email="new@example.org", guardian_change="correction")
    assert world.profile.date_of_birth == "2015-03-01"
    assert world.guardian() == (None, "Pat Young", "new@example.org", "+1 555 0100") and world.revoked == []


def test_a_blank_contact_clears_only_when_the_guardian_is_named(world):
    world.save(guardian_name="Pat Young", guardian_phone="")
    assert world.guardian() == (None, "Pat Young", "pat@example.org", "") and world.revoked == []


def test_a_different_guardian_still_ends_the_consent(world):
    world.save(guardian_name="Lee Other")
    assert world.profile.guardian_name == "Lee Other" and world.revoked == [1]


def test_naming_someone_other_than_the_linked_account_drops_the_link_and_the_consent(world):
    world.profile = _profile(guardian_user=_account(5, "Ada Account"), guardian_name="")
    world.save(guardian_name="Lee Other")
    assert world.guardian()[:2] == (None, "Lee Other") and world.revoked == [1]


def test_a_cleared_record_still_needs_an_age_to_be_recorded_again(world):
    world.profile.cleared_at = object()
    with pytest.raises(ValidationError):
        world.save(guardian_name="Pat Young")


def test_removing_the_guardian_is_its_own_audited_action(world):
    minors.remove_guardian(SimpleNamespace(pk=9), SimpleNamespace(pk=1), SimpleNamespace(pk=40))
    assert world.guardian() == (None, "", "", "") and world.revoked == [1]
    assert world.audited == ["membership.guardian_consent_revoked", "membership.minor_guardian_removed"]


def test_remove_guardian_is_refused_together_with_other_changes():
    alone = MinorRecordInputSerializer(data={"user_id": 40, "remove_guardian": True})
    assert alone.is_valid(), alone.errors
    mixed = MinorRecordInputSerializer(data={"user_id": 40, "remove_guardian": True, "guardian_name": "Pat"})
    assert not mixed.is_valid() and "remove_guardian" in mixed.errors


# screens-07 r3 F1 (decision 2291): a corrected address used to leave a wrongly connected stranger in place.
LINKED = {"guardian_user": _account(5, "Ada Account", "pat@example.org"), "guardian_name": "Pat Young"}


def test_a_new_address_over_a_connected_account_asks_first(world):
    world.profile = _profile(**LINKED)
    with pytest.raises(ValidationError) as refused:
        world.save(guardian_user=world.profile.guardian_user, guardian_email="pat.l@example.org")
    assert "guardian_change" in refused.value.detail and world.revoked == []


def test_a_correction_disconnects_the_wrong_account_and_ends_only_what_it_signed(world):
    world.profile = _profile(**LINKED)
    world.save(guardian_user=world.profile.guardian_user, guardian_email="pat.l@example.org", guardian_change="correction")
    assert world.guardian() == (None, "Pat Young", "pat.l@example.org", "+1 555 0100")
    assert world.signed[0]["method"] == "guardian_account"
    assert not [key for key in world.signed[0] if key.startswith("guardian_user")]  # r4 F3: it may name an account merged since
    assert "membership.minor_guardian_disconnected" in world.audited


def test_a_correction_to_the_connected_accounts_own_address_keeps_it(world):
    world.profile = _profile(**{**LINKED, "guardian_email": "old@example.org"})
    world.save(guardian_user=world.profile.guardian_user, guardian_email="Pat@example.org")
    assert world.profile.guardian_user_id == 5 and world.revoked == []


def test_another_person_replaces_the_guardian_and_ends_every_consent(world):
    world.profile = _profile(**LINKED)
    world.save(guardian_email="lee@example.org", guardian_change="another_person")
    assert world.guardian() == (None, "", "lee@example.org", "") and world.revoked == [1]
    assert "method" not in world.signed[0]


def test_another_person_must_be_said_who():
    data = MinorRecordInputSerializer(data={"user_id": 40, "guardian_change": "another_person"})
    assert not data.is_valid() and "guardian_change" in data.errors


def test_the_connected_account_can_leave_and_staff_are_told(world, monkeypatch):
    told = []
    monkeypatch.setattr(guardian_change, "MinorProfile", minors.MinorProfile)
    monkeypatch.setattr(guardian_change, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(guardian_change, "lock_makerspace", create_autospec(guardian_change.lock_makerspace, return_value=None))
    monkeypatch.setattr(notifications_guardian, "notify_declined", told.append)
    world.profile = _profile(**LINKED)
    guardian_change.leave(world.profile.guardian_user, world.profile.makerspace, 6)
    assert world.profile.guardian_user_id is None and told == [world.profile]
    assert world.signed[0]["method"] == "guardian_account" and "guardian_user_id" not in world.signed[0]
    assert world.audited == ["membership.guardian_consent_revoked", "membership.minor_guardian_disconnected"]


# screens-07 r3 F2: naming a guardian recorded without a name ended the consent, and swapping their e-mail did not.
@pytest.mark.parametrize("contact, sent", [
    ({"guardian_phone": ""}, {"guardian_name": "Pat Young"}),
    ({"guardian_email": ""}, {"guardian_name": "Pat Young", "guardian_change": "correction"}),
    ({"guardian_email": ""}, {"guardian_phone": "001 (555) 01-00"}),
    ({"guardian_email": ""}, {"guardian_phone": "+1 555 0199", "guardian_change": "correction"}),
    ({"guardian_phone": ""}, {"guardian_email": "pat.l@example.org", "guardian_change": "correction"}),
], ids=["named-like-the-signature", "same-person-named", "same-number-written-otherwise", "number-corrected", "said-to-be-a-correction"])
def test_completing_an_unnamed_guardian_keeps_the_consent(world, contact, sent):
    world.signer = "Pat Young"
    world.profile = _profile(guardian_name="", **contact)
    world.save(**sent)
    assert world.revoked == []


@pytest.mark.parametrize("contact, sent", [
    ({}, {"guardian_email": "lee@example.org"}),
    ({}, {"guardian_name": "Lee Other", "guardian_email": "lee@example.org"}),
    ({"guardian_email": ""}, {"guardian_phone": "+1 555 0199"}),
    ({"guardian_email": ""}, {"guardian_name": "Lee Other"}),
], ids=["other-email", "other-email-and-name", "other-phone", "a-name-on-a-shared-phone"])
def test_changing_the_only_contact_of_an_unnamed_guardian_ends_the_consent(world, contact, sent):
    world.profile = _profile(guardian_name="", **contact)
    world.save(**sent)
    assert world.revoked == [1]


# screens-07 r4 F1: a change decided on an older record reconnected a removed guardian or replaced the right one.
STAFF, CHILD = SimpleNamespace(pk=9), SimpleNamespace(pk=40)


def _changes(world, version):
    space = world.profile.makerspace
    return {
        "save": lambda: world.save(guardian_name="Pat Young", guardian_phone="+1 555 0199", record_version=version),
        "remove": lambda: minors.remove_guardian(STAFF, space, CHILD, version),
    }


@pytest.mark.parametrize("change", ["save", "remove"])
def test_a_change_on_an_older_record_is_refused_with_the_current_one(world, change):
    version = guardian_change.record_version(world.profile)
    world.profile = _profile(guardian_name="Lee Other", updated_at=SAVED + timedelta(seconds=1))
    with pytest.raises(guardian_change.RecordChanged) as refused:
        _changes(world, version)[change]()
    assert (refused.value.status_code, refused.value.error_code) == (409, "stale_minor_version")
    assert refused.value.profile is world.profile and world.profile.guardian_name == "Lee Other"
    assert world.revoked == [] and world.audited == []
    _changes(world, guardian_change.record_version(world.profile))[change]()


# screens-07 r5 F1: "Record a minor" for somebody already recorded replaced the guardian or the birth date.
@pytest.mark.parametrize("cleared", [None, SAVED], ids=["recorded", "no-longer-a-minor"])
@pytest.mark.parametrize("typed", [{"guardian_name": "Lee Other"}, {"guardian_email": "lee@example.org"}, {}],
                         ids=["other-name", "only-an-email", "only-a-birth-date"])
def test_a_new_record_never_changes_an_existing_one(world, typed, cleared):
    world.profile.cleared_at = cleared
    with pytest.raises(guardian_change.AlreadyRecorded) as refused:
        world.save(date_of_birth="2014-03-01", only_new=True, **typed)
    assert (refused.value.status_code, refused.value.error_code) == (409, "minor_already_recorded")
    assert refused.value.profile is world.profile and world.profile.date_of_birth == "2015-03-01"
    assert world.guardian() == KEPT and world.profile.cleared_at is cleared
    assert (world.revoked, world.audited, world.mailed) == ([], [], [])


def test_somebody_no_longer_a_minor_is_recorded_again_by_naming_that_record(world):
    world.profile.cleared_at = SAVED
    world.save(date_of_birth="2014-03-01", record_version=guardian_change.record_version(world.profile))
    assert world.profile.cleared_at is None and world.guardian() == KEPT and world.revoked == []


# screens-07 r7 F1: these change what the dialog decides on without saving the record.
@pytest.mark.parametrize("change", [
    lambda world: setattr(world, "consent_pk", 28), lambda world: world.revoked.append(1), lambda world: setattr(world, "signer", None),
    lambda world: setattr(world.profile, "guardian_user", _account(6, "Ada Account")),
    lambda world: setattr(world.profile, "guardian_user", _account(5, "Ada Married")),
    lambda world: setattr(world.profile, "guardian_user", _account(5, "Ada Account", "new@example.org")),
    lambda world: setattr(world.profile, "guardian_phone", ""), lambda world: setattr(world.profile, "date_of_birth", ""),
], ids=["signed-again", "revoked", "expired", "account-merged", "account-renamed", "account-address", "contact-erased", "birth-date-erased"])
def test_what_is_written_elsewhere_is_a_new_version(world, change):
    world.profile = _profile(guardian_user=_account(5, "Ada Account"))
    version = guardian_change.record_version(world.profile)
    assert guardian_change.record_version(world.profile) == version and "Ada" not in version and len(version) <= 80
    change(world)
    signed_before, told = len(world.revoked), world.profile.guardian_email
    with pytest.raises(guardian_change.RecordChanged):
        world.save(guardian_name="Lee Other", record_version=version)
    assert len(world.revoked) == signed_before and world.audited == [] and world.profile.guardian_email == told


# screens-07 r4 F2 (decision 2313): every save mailed the guardian again, without the daily limit.
def test_only_a_new_or_changed_address_is_mailed(world):
    for day in range(1, 7):
        world.save(date_of_birth=f"2014-03-0{day}", guardian_email="Pat@example.org")
        assert world.profile.guardian_link_due is None
    world.save(guardian_name="Pat Young", guardian_phone="+1 555 0199")
    assert world.mailed == []
    world.save(guardian_email="pat.l@example.org")
    assert world.mailed == ["pat.l@example.org"] and world.profile.guardian_link_due is True
    world.profile.cleared_at = SAVED  # recorded again after it was closed: a new record
    world.save(date_of_birth="2014-03-01")
    assert world.mailed == ["pat.l@example.org"] * 2


# screens-07 r4 F5: the notice said the consents had ended while a desk signature still admitted the child.
@pytest.mark.parametrize("desk", [True, False])
def test_the_notice_says_when_a_desk_signature_still_counts(monkeypatch, desk):
    told = []
    monkeypatch.setattr(minors, "current_consent", lambda profile, *_rest: object() if desk else None)
    monkeypatch.setattr(notifications_guardian, "_cannot_see", lambda profile: [])
    monkeypatch.setattr(notifications_guardian, "staff_link", lambda space, path: path)
    monkeypatch.setattr(notifications_guardian, "staff_fanout", lambda **values: told.append(str(values["staff_body"]())))
    profile = _profile(pk=6, makerspace=SimpleNamespace(pk=1, name="Rivera Lab"))
    getattr(notifications_guardian.notify_declined, "__wrapped__", notifications_guardian.notify_declined)(profile)
    assert ("A signature taken at the desk still counts." in told[0]) is desk


# screens-07 r5 F4: the signature went onto whatever text was active, read or not.
def test_nobody_signs_a_text_they_were_not_shown(world, monkeypatch):
    created = []
    terms = SimpleNamespace(pk=2, version="v2")
    monkeypatch.setattr(minors, "active_terms", lambda space: terms)
    monkeypatch.setattr(minors, "policy_for", lambda space: SimpleNamespace(consent_valid_days=365))
    monkeypatch.setattr(minors, "MinorProfile", SimpleNamespace(objects=SimpleNamespace(
        select_for_update=lambda: SimpleNamespace(get=lambda **kw: world.profile))))
    monkeypatch.setattr(minors, "GuardianConsent", SimpleNamespace(
        Method=minors.GuardianConsent.Method if hasattr(minors.GuardianConsent, "Method") else guardian_change.GuardianConsent.Method,
        objects=SimpleNamespace(create=lambda **kw: created.append(kw) or SimpleNamespace(pk=1))))
    world.profile.pk = 6

    def sign(**shown):
        return minors.sign_consent(STAFF, world.profile, "Pat Young", accepted=True, method="staff_recorded", **shown)

    with pytest.raises(guardian_change.CommunityError) as refused:
        sign(terms_version="v1")
    assert (refused.value.status_code, refused.value.error_code) == (409, "guardian_terms_changed")
    assert created == [] and world.audited == []
    sign(terms_version="v2")
    sign()  # an API caller that does not say what was shown
    assert [row["terms_version"] for row in created] == ["v2", "v2"]


# screens-07 r5 F5: "No longer a minor" on an old list, after the age was corrected.
def test_a_corrected_age_is_seen_before_the_record_is_closed(world, monkeypatch):
    row = lambda *args, **kw: SimpleNamespace(select_for_update=lambda **kw: SimpleNamespace(get=lambda: world.profile))  # noqa: E731
    monkeypatch.setattr(minors, "MinorProfile", SimpleNamespace(objects=SimpleNamespace(
        select_related=lambda *args: SimpleNamespace(filter=lambda **kw: None))))
    monkeypatch.setattr(minors, "lock_related_makerspaces", row)
    world.profile.pk = 6
    old = guardian_change.record_version(world.profile)
    world.profile.updated_at = SAVED + timedelta(seconds=1)
    with pytest.raises(guardian_change.RecordChanged):
        minors.clear_minor(STAFF, world.profile, old)
    assert world.profile.cleared_at is None and world.audited == []
    minors.clear_minor(STAFF, world.profile, guardian_change.record_version(world.profile))
    assert world.profile.cleared_at is not None and world.audited == ["membership.minor_cleared"]
    assert minors.clear_minor(STAFF, world.profile, old) is world.profile  # already closed: a second press changes nothing
