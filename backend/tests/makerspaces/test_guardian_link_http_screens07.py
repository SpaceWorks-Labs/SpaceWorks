"""screens-07 r2 F1 and F2 over HTTP: a guardian recorded by e-mail gets a link, connects their account and signs."""
import uuid
from urllib.parse import unquote

import pytest
from django.db import transaction
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import account_merge_shell
from apps.audit.models import AuditLog
from apps.makerspaces import guardian_link, minors
from apps.makerspaces.guardian_change import record_version
from apps.makerspaces.models import MakerspaceMembership, MinorProfile
from tests.accounts.ua1_helpers import guc
from tests.makerspaces.l4_helpers import features_on
from tests.makerspaces.test_flow_member_minors_http_gmem3 import _staff, _url
from tests.makerspaces.test_membership_j1 import space as new_space, user
from tests.makerspaces.test_minors_consent import _born, _connect, _setup

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def mails(monkeypatch):
    from types import SimpleNamespace
    sent = []
    monkeypatch.setattr("apps.integrations.dispatch_outbox.dispatch_email",
                        lambda **mail: sent.append(mail) or SimpleNamespace(status="sent"))
    return sent


def _account(name, email):
    account = user(name)
    account.email = email
    account.save(update_fields=["email"])  # a new address always loses its confirmation
    account.email_verified_at = timezone.now()
    account.save(update_fields=["email_verified_at"])
    return account


def test_the_link_connects_the_right_account_once_and_the_guardian_signs(mails):
    space, staff, child = _setup("guardian-link")
    _connect(space, child)
    saved = _staff(staff).post(_url("admin-minors", space), {
        "user_id": child.pk, "date_of_birth": _born(12), "guardian_name": "Pat", "guardian_email": "pat@example.org"}, format="json")
    assert saved.status_code == 201 and saved.data["guardian_link_sent"] is True
    token = unquote(mails[0]["text_body"].split("#guardian=")[1].split()[0])
    url = _url("member-guardian-consents", space)
    wrong = _staff(_account("gl-wrong", "sam@example.org")).post(url, {"token": token}, format="json")
    assert (wrong.status_code, str(wrong.data["code"])) == (403, "guardian_link_other_email")
    pat = _account("gl-pat", "pat@example.org")
    page = _staff(pat).post(url, {"token": token}, format="json")
    assert page.status_code == 200 and len(page.data["dependents"]) == 1
    assert _staff(pat).post(url, {"token": token}, format="json").status_code == 200
    assert AuditLog.objects.filter(action="membership.minor_guardian_linked", makerspace=space).count() == 1
    profile = MinorProfile.objects.get(user=child, makerspace=space)
    assert profile.guardian_user_id == pat.pk and minors.current_consent(profile) is None  # the link signs nothing


def test_a_later_address_change_ends_the_link(mails):
    space, staff, child = _setup("guardian-link-late")
    _connect(space, child)
    profile = minors.record_minor(staff, space, child, date_of_birth=_born(12), guardian_name="Pat", guardian_email="pat@example.org")
    token = guardian_link.make_token(profile)
    minors.record_minor(staff, space, child, date_of_birth=_born(12), guardian_email="pat.l@example.org")
    late = _staff(_account("gl-late", "pat@example.org")).post(_url("member-guardian-consents", space), {"token": token}, format="json")
    assert (late.status_code, str(late.data["code"])) == (404, "guardian_link_invalid")


def test_a_guardian_who_left_the_space_stays_on_a_phone_correction(mails):
    space, staff, child = _setup("guardian-kept")
    _connect(space, child)
    guardian = user("gl-gone")
    version = record_version(minors.record_minor(staff, space, child, date_of_birth=_born(12), guardian_user=guardian))
    assert not MakerspaceMembership.objects.filter(user=guardian, makerspace=space).exists()
    saved = _staff(staff).post(_url("admin-minors", space), {
        "user_id": child.pk, "date_of_birth": _born(12), "guardian_user_id": guardian.pk, "guardian_phone": "+14155550123",
        "record_version": version}, format="json")
    assert saved.status_code == 201 and saved.data["guardian_user_id"] == guardian.pk and mails == []


def _change(client, url, child, **values):
    """Save a change on the record as it is now."""
    version = record_version(MinorProfile.objects.get(user=child))
    return client.post(url, {"user_id": child.pk, "record_version": version, **values}, format="json")


def _connected(slug, email="pat@example.org"):
    space, staff, child = _setup(slug)
    _connect(space, child)
    profile = minors.record_minor(staff, space, child, date_of_birth=_born(12), guardian_name="Pat", guardian_email=email)
    stranger = _account(f"{slug}-s", email)
    guardian_link.claim(stranger, space, guardian_link.make_token(profile))
    profile.refresh_from_db()
    minors.sign_consent(stranger, profile, "A Stranger", accepted=True, method="guardian_account")
    return space, staff, child, profile, stranger


def test_correcting_a_mistyped_address_disconnects_the_stranger_and_mails_the_right_one(mails):
    space, staff, child, profile, stranger = _connected("guardian-typo")
    listed = _staff(staff).get(_url("admin-minors", space)).data["results"][0]
    assert listed["guardian_account_email"] == "pat@example.org"
    body = {"user_id": child.pk, "guardian_user_id": stranger.pk, "guardian_email": "pat.l@example.org",
            "record_version": listed["record_version"]}
    asked = _staff(staff).post(_url("admin-minors", space), body, format="json")
    assert asked.status_code == 400 and "guardian_change" in str(asked.data)
    saved = _staff(staff).post(_url("admin-minors", space), {**body, "guardian_change": "correction"}, format="json")
    assert (saved.data["guardian_user_id"], saved.data["consent_state"], saved.data["guardian_link_sent"]) == (None, "none", True)
    assert mails[-1]["to_email"] == "pat.l@example.org"
    assert _staff(stranger).get(_url("member-guardian-consents", space)).data["dependents"] == []


def test_the_connected_account_can_say_it_is_not_the_guardian(mails):
    from apps.integrations.models import NotificationEnvelope
    space, staff, child, profile, stranger = _connected("guardian-not-me")
    url = _url("member-guardian-leave", space, profile.pk)
    elsewhere = new_space("guardian-not-me-b")  # minors on, so the 404 below is about the record, not the module
    elsewhere.enabled_modules = sorted(set(elsewhere.enabled_modules or []) | {"membership"})
    elsewhere.save(update_fields=["enabled_modules"])
    features_on(elsewhere, "minors")
    assert _staff(stranger).post(_url("member-guardian-leave", elsewhere, profile.pk)).status_code == 404
    assert _staff(staff).post(url).status_code == 404  # only the connected account itself
    assert APIClient().post(url).status_code in (401, 403)
    left = _staff(stranger).post(url)
    assert left.status_code == 200 and left.data["dependents"] == []
    profile.refresh_from_db()
    assert profile.guardian_user_id is None and minors.current_consent(profile) is None
    assert _staff(stranger).post(url).status_code == 404
    assert AuditLog.objects.filter(makerspace=space, action="membership.minor_guardian_disconnected").count() == 1
    assert NotificationEnvelope.objects.filter(makerspace=space, event="guardian_declined", audience="staff").exists()


def _merge_into(account, survivor):
    """The write that ends an account merge; only a unification run may make it."""
    with transaction.atomic():
        guc("app.account_unification_run_id", uuid.uuid4())
        account_merge_shell.shell(account, survivor, timezone.now())


def _by_mail(slug):
    space, staff, child = _setup(slug)
    _connect(space, child)
    return space, staff, minors.record_minor(staff, space, child, date_of_birth=_born(12), guardian_name="Pat",
                                             guardian_email="pat@example.org")


def test_staff_send_the_link_again_and_the_old_one_ends(mails):
    space, staff, profile = _by_mail("guardian-again")
    old = guardian_link.make_token(profile)
    sent = _staff(staff).post(_url("admin-minor-guardian-link", space, profile.pk))
    assert sent.status_code == 200 and sent.data["guardian_link_sent"] is True and len(mails) == 1
    pat, url = _account("gl-again", "pat@example.org"), _url("member-guardian-consents", space)
    late = _staff(pat).post(url, {"token": old}, format="json")
    assert (late.status_code, str(late.data["code"])) == (404, "guardian_link_invalid")
    fresh = unquote(mails[0]["text_body"].split("#guardian=")[1].split()[0])
    assert _staff(pat).post(url, {"token": fresh}, format="json").status_code == 200
    assert AuditLog.objects.filter(makerspace=space, action="membership.minor_guardian_link_resent").count() == 1


def test_a_resend_is_refused_when_no_link_is_needed_or_too_often(mails):
    space, staff, profile = _by_mail("guardian-often")
    url = _url("admin-minor-guardian-link", space, profile.pk)
    assert [_staff(staff).post(url).status_code for _ in range(5)] == [200] * 4 + [429]  # the save sent the first
    minors.clear_minor(staff, profile)
    refused = _staff(staff).post(url)
    assert (refused.status_code, str(refused.data["code"])) == (409, "guardian_link_not_needed")


def test_staff_of_another_unit_or_space_cannot_send_the_link(mails):
    from tests.admin_api.test_member_scope_b15 import World, _minor, authenticated_client
    world = World("guardian-unit")
    theirs = _minor(world, world.far)
    url = world.url("admin-minor-guardian-link", profile_id=theirs.pk)
    assert authenticated_client(world.lead).post(url).status_code == 404
    space, staff, _profile = _by_mail("guardian-elsewhere")
    assert _staff(staff).post(_url("admin-minor-guardian-link", space, theirs.pk)).status_code == 404
    assert _staff(world.far.user).post(url).status_code in (403, 404) and mails == []


# screens-07 r4 F1
def test_an_old_dialog_neither_reconnects_nor_signs_nor_sends(mails):
    space, staff, child, profile, stranger = _connected("guardian-stale")
    url, client = _url("admin-minors", space), _staff(staff)
    old = client.get(url).data["results"][0]["record_version"]
    assert _staff(stranger).post(_url("member-guardian-leave", space, profile.pk)).status_code == 200
    phone = {"user_id": child.pk, "guardian_user_id": stranger.pk, "guardian_phone": "+14155550123", "record_version": old}
    late = client.post(url, phone, format="json")
    assert (late.status_code, str(late.data["code"])) == (409, "stale_minor_version")
    assert late.data["current"]["guardian_user_id"] is None and late.data["current"]["record_version"] != old
    signed = client.post(_url("admin-minor-consent-record", space, profile.pk),
                         {"signed_name": "Pat", "accepted": True, "record_version": old}, format="json")
    sent = client.post(_url("admin-minor-guardian-link", space, profile.pk), {"record_version": old}, format="json")
    removed = client.post(url, {"user_id": child.pk, "remove_guardian": True, "record_version": old}, format="json")
    assert [row.status_code for row in (signed, sent, removed)] == [409] * 3 and mails == []
    profile.refresh_from_db()
    assert (profile.guardian_user_id, profile.guardian_email, profile.guardian_phone) == (None, "pat@example.org", "")
    assert minors.current_consent(profile) is None


# screens-07 r4 F2 (decision 2313)
def test_only_a_new_address_is_mailed_and_never_one_whose_owner_said_not_me(mails):
    space, staff, child, profile, stranger = _connected("guardian-refused")
    client, url = _staff(staff), _url("admin-minors", space)
    assert _staff(stranger).post(_url("member-guardian-leave", space, profile.pk)).status_code == 200
    assert client.get(url).data["results"][0]["guardian_refused"] is True
    for years in range(9, 15):
        saved = _change(client, url, child, date_of_birth=_born(years))
        assert saved.status_code == 201 and "guardian_link_sent" not in saved.data
    again = client.post(_url("admin-minor-guardian-link", space, profile.pk))
    assert (again.status_code, str(again.data["code"])) == (409, "guardian_link_refused") and mails == []
    other = _change(client, url, child, guardian_email="pat.l@example.org")
    assert other.data["guardian_link_sent"] is True and other.data["guardian_refused"] is False
    back = _change(client, url, child, guardian_email="pat@example.org")
    assert back.data["guardian_link_sent"] is False and [mail["to_email"] for mail in mails] == ["pat.l@example.org"]


# screens-07 r4 F3: the merge moves the record's guardian and leaves the signed consent on the old account.
@pytest.mark.parametrize("how", ["leave", "correction"])
def test_a_merged_accounts_consent_ends_with_the_disconnect(mails, how):
    space, staff, child, profile, stranger = _connected(f"guardian-merged-{how}")
    minors.sign_consent(staff, profile, "Pat at the desk", accepted=True, method="staff_recorded")
    survivor = user(f"gl-survivor-{how}")
    MinorProfile.objects.filter(pk=profile.pk).update(guardian_user=survivor)
    _merge_into(stranger, survivor)
    if how == "leave":
        assert _staff(survivor).post(_url("member-guardian-leave", space, profile.pk)).status_code == 200
    else:
        saved = _change(_staff(staff), _url("admin-minors", space), child,
                        guardian_email="pat.l@example.org", guardian_change="correction")
        assert saved.status_code == 201
    live = profile.consents.filter(revoked_at__isnull=True)
    assert [row.method for row in live] == ["staff_recorded"]


# screens-07 r5 F1
@pytest.mark.parametrize("cleared", [False, True], ids=["recorded", "no-longer-a-minor"])
def test_recording_somebody_again_changes_nothing_and_shows_the_record(mails, cleared):
    space, staff, child, profile, stranger = _connected(f"guardian-twice-{cleared}")
    if cleared:
        minors.clear_minor(staff, profile)
    client, url = _staff(staff), _url("admin-minors", space)
    before = MinorProfile.objects.filter(pk=profile.pk).values().get()
    for typed in ({"guardian_name": "Lee Other"}, {"guardian_email": "lee@example.org"}, {}):
        refused = client.post(url, {"user_id": child.pk, "date_of_birth": _born(10), **typed}, format="json")
        assert (refused.status_code, str(refused.data["code"])) == (409, "minor_already_recorded")
        assert refused.data["current"]["guardian_user_id"] == stranger.pk and refused.data["current"]["id"] == profile.pk
    assert MinorProfile.objects.filter(pk=profile.pk).values().get() == before and mails == []
    assert profile.consents.filter(revoked_at__isnull=True).count() == 1
    named = client.post(url, {"user_id": child.pk, "date_of_birth": _born(10),
                              "record_version": refused.data["current"]["record_version"]}, format="json")
    assert named.status_code == 201 and named.data["cleared_at"] is None and named.data["consent_state"] == "valid"


# screens-07 r5 F2 (decision 2324)
@pytest.mark.parametrize("answer, kept", [("correction", True), (None, False)])
def test_a_corrected_name_keeps_the_account_and_its_consent(mails, answer, kept):
    space, staff, child, profile, stranger = _connected(f"guardian-name-{kept}")
    saved = _change(_staff(staff), _url("admin-minors", space), child, guardian_name="Pat Young",
                    **({"guardian_change": answer} if answer else {}))
    assert saved.status_code == 201 and saved.data["guardian_name"] == "Pat Young" and mails == []
    assert (saved.data["guardian_user_id"], saved.data["consent_state"]) == ((stranger.pk, "valid") if kept else (None, "none"))
    noted = AuditLog.objects.filter(makerspace=space, action="membership.minor_guardian_corrected")
    assert [row.meta["changed"] for row in noted] == ([["name"]] if kept else [])


# screens-07 r5 F3
@pytest.mark.parametrize("how", ["new-address", "merged"])
def test_not_me_blocks_the_address_the_link_went_to(mails, how):
    space, staff, child, profile, stranger = _connected(f"guardian-block-{how}")
    people, leaving = type(stranger).objects, stranger
    if how == "merged":
        leaving = _account("gl-block-survivor", "survivor@example.org")
        MinorProfile.objects.filter(pk=profile.pk).update(guardian_user=leaving)
        _merge_into(stranger, leaving)
    else:
        people.filter(pk=stranger.pk).update(email="moved@example.org")
        leaving = people.get(pk=stranger.pk)
    assert _staff(leaving).post(_url("member-guardian-leave", space, profile.pk)).status_code == 200
    client, url = _staff(staff), _url("admin-minors", space)
    for email in ("pat.l@example.org", "pat@example.org"):
        saved = _change(client, url, child, guardian_email=email, guardian_change="correction")
    assert saved.data["guardian_link_sent"] is False and saved.data["guardian_refused"] is True
    assert [mail["to_email"] for mail in mails] == ["pat.l@example.org"]
    minors.clear_minor(staff, profile)
    again = _change(client, url, child, date_of_birth=_born(12))
    assert again.data["guardian_link_sent"] is False and len(mails) == 1


# screens-07 r5 F4
def test_a_signature_on_an_older_text_is_refused_online_and_at_the_desk(mails):
    space, staff, child, profile, stranger = _connected("guardian-terms-late")
    before = profile.consents.count()
    minors.publish_terms(staff, space, "I consent, and I will be there.", "v2")
    body = {"signed_name": "Pat", "accepted": True, "terms_version": "v1"}
    routes = [(stranger, _url("member-guardian-consent-sign", space, profile.pk)),
              (staff, _url("admin-minor-consent-record", space, profile.pk))]
    for account, url in routes:
        late = _staff(account).post(url, body, format="json")
        assert (late.status_code, str(late.data["code"])) == (409, "guardian_terms_changed")
    assert profile.consents.count() == before and minors.current_consent(profile) is None
    for account, url in routes:
        assert _staff(account).post(url, {**body, "terms_version": "v2"}, format="json").data["terms_version"] == "v2"


# screens-07 r5 F5
def test_an_old_list_does_not_close_a_record_whose_age_was_corrected(mails):
    space, staff, child = _setup("guardian-late-clear")
    _connect(space, child)
    old = record_version(minors.record_minor(staff, space, child, date_of_birth=_born(17)))
    profile = MinorProfile.objects.get(user=child)
    assert _change(_staff(staff), _url("admin-minors", space), child, date_of_birth=_born(12)).status_code == 201
    late = _staff(staff).post(_url("admin-minor-clear", space, profile.pk), {"record_version": old}, format="json")
    assert (late.status_code, str(late.data["code"]), late.data["current"]["age"]) == (409, "stale_minor_version", 12)
    profile.refresh_from_db()
    assert profile.cleared_at is None
    now = {"record_version": late.data["current"]["record_version"]}
    assert _staff(staff).post(_url("admin-minor-clear", space, profile.pk), now, format="json").status_code == 200


# screens-07 r6 F1: a phone, then an e-mail, then a name carried the first parent's signature to somebody else.
@pytest.mark.parametrize("name, kept", [("Lee Other", False), ("Pat Signer", True)])
def test_a_name_added_later_is_compared_with_who_signed(mails, name, kept):
    space, staff, child = _setup(f"guardian-steps-{kept}".lower())
    _connect(space, child)
    profile = minors.record_minor(staff, space, child, date_of_birth=_born(12), guardian_phone="+14155550123")
    minors.sign_consent(staff, profile, "Pat Signer", accepted=True, method="staff_recorded")
    row = _staff(staff).get(_url("admin-minors", space)).data["results"][0]
    assert row["current_consent_signer"] == "Pat Signer"
    mail = _staff(staff).post(_url("admin-minors", space), {"user_id": child.pk, "record_version": row["record_version"],
                              "guardian_email": "lee@example.org", "guardian_change": "correction"}, format="json")
    assert mail.data["consent_state"] == "valid" and mail.data["guardian_link_sent"] is False
    named = _staff(staff).post(_url("admin-minors", space), {"user_id": child.pk, "record_version": mail.data["record_version"],
                               "guardian_name": name}, format="json")
    assert named.data["consent_state"] == ("valid" if kept else "none")


def _inbox(space, on=True):
    """Members of the space get this notice in their inbox, or nowhere: e-mail for it is off by default."""
    from apps.integrations.models import NotificationPreference
    space.refresh_from_db()
    space.enabled_modules = sorted(set(space.enabled_modules) | {"notifications"})
    space.enabled_features = sorted(set(space.enabled_features) | {"notifications.member_inbox"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    for channel in ("in_app", "email"):
        NotificationPreference.objects.update_or_create(
            makerspace=space, feature="members", channel=channel, defaults={"enabled": on and channel == "in_app"})


# screens-07 r8 F1
@pytest.mark.parametrize("why", ["suspended", "deletion", "left", "muted", "channels"])
def test_a_guardian_no_message_can_reach_is_not_said_to_be_asked(mails, why):
    from apps.integrations.models import NotificationEnvelope
    space, staff, _child, profile, guardian = _connected(f"guardian-unreached-{why}")
    minors.revoke_consent(staff, minors.current_consent(profile))
    _inbox(space, on=why != "channels")
    if why == "suspended":
        guardian.access_status = "suspended"
        guardian.save(update_fields=["access_status"])
    elif why == "deletion":
        guardian.deletion_requested_at = timezone.now()
        guardian.save(update_fields=["deletion_requested_at"])
    elif why in ("left", "muted"):
        _connect(space, guardian)
        MakerspaceMembership.objects.filter(makerspace=space, user=guardian).update(
            **({"status": "revoked"} if why == "left" else {"receives_notifications": False}))
    before = NotificationEnvelope.objects.filter(makerspace=space).count()
    asked = _staff(staff).post(_url("admin-minor-guardian-link", space, profile.pk))
    assert asked.status_code == 200 and asked.data["guardian_asked"] is False
    assert not AuditLog.objects.filter(makerspace=space, action="membership.minor_guardian_asked_again").exists()
    assert NotificationEnvelope.objects.filter(makerspace=space).count() == before  # the trial envelope is gone


# screens-07 r6 F2: nobody asked a connected guardian again after their consent had ended.
def test_a_connected_guardian_is_asked_again_after_the_consent_ended(mails):
    from apps.integrations.models import NotificationEnvelope
    space, staff, _child, profile, _guardian = _connected("guardian-ask-again")
    _inbox(space)
    url = _url("admin-minor-guardian-link", space, profile.pk)
    notices = NotificationEnvelope.objects.filter(makerspace=space, event="guardian_consent_requested")
    assert _staff(staff).post(url).status_code == 409  # the consent is on file
    minors.revoke_consent(staff, minors.current_consent(profile))
    before = notices.count()
    asked = _staff(staff).post(url)
    assert asked.status_code == 200 and asked.data["guardian_asked"] is True and "guardian_link_sent" not in asked.data
    assert notices.count() == before + 1
    minors.record_minor(staff, space, profile.user, date_of_birth=_born(11))  # a save asks nobody again
    assert notices.count() == before + 1
    again = _staff(staff).post(url)
    assert (again.status_code, str(again.data["code"])) == (429, "guardian_asked_recently")
    assert AuditLog.objects.filter(makerspace=space, action="membership.minor_guardian_asked_again").count() == 1


# screens-07 r7 F1: a save on a list read before the signature ended a consent that was a minute old.
@pytest.mark.parametrize("ends", [False, True], ids=["signed", "revoked"])
def test_a_signature_or_its_end_makes_the_open_dialog_old(mails, ends):
    space, staff, child = _setup(f"guardian-meanwhile-{ends}".lower())
    _connect(space, child)
    profile = minors.record_minor(staff, space, child, date_of_birth=_born(12), guardian_name="Pat")
    if ends:
        consent = minors.sign_consent(staff, profile, "Pat", accepted=True, method="staff_recorded")
    row = _staff(staff).get(_url("admin-minors", space)).data["results"][0]
    if ends:
        minors.revoke_consent(staff, consent)
    else:
        minors.sign_consent(staff, profile, "Pat", accepted=True, method="staff_recorded")
    body = {"user_id": child.pk, "record_version": row["record_version"], "guardian_phone": "+14155550123"}
    late = _staff(staff).post(_url("admin-minors", space), body, format="json")
    assert (late.status_code, str(late.data["code"])) == (409, "stale_minor_version")
    assert late.data["current"]["consent_state"] == ("none" if ends else "valid")
    profile.refresh_from_db()
    assert profile.guardian_phone == "" and (minors.current_consent(profile) is None) is ends
