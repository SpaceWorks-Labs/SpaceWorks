"""Decision 2348: a one-space restore never brings back what somebody withdrew since the backup, without a database.

Outside ``tests/backup`` on purpose: the fixture of that folder needs ``os.O_NOFOLLOW``, so nothing there runs on Windows.
"""

import json
from types import SimpleNamespace

import pytest
from django.apps import apps

from apps.backup import space_restore_answers as answers
from apps.backup import space_restore_choices as choices
from apps.backup import space_restore_skips as skips
from apps.backup import space_restore_withdrawals as withdrawals
from apps.backup.space_restore_plan import SpaceArchive, file_name
from apps.backup.space_restore_stale import StaleRows

SPACE = SimpleNamespace(pk=1)
THEN, NOW = "2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z"
CARD, IDCARD = "makerspaces.MemberCard", "id_programmes.IdProgrammeCard"
CONSENT, ANSWER = "makerspaces.MembershipConsent", withdrawals.ANSWER
ERASURE, MEMBER = choices.ERASURE, withdrawals.MEMBERSHIP


def _row(label, **values):
    """One stored row: every column with its default, then ``values``."""
    fields = {}
    for field in apps.get_model(label)._meta.local_fields:
        if field.serialize and not field.primary_key:
            default = field.get_default() if field.has_default() else ("" if not field.null else None)
            fields[field.name] = default if isinstance(default, (str, int, bool, list, dict, type(None))) else str(default)
    assert not values.keys() - fields.keys()
    return {**fields, **values}


@pytest.fixture
def restore(tmp_path, monkeypatch):
    """``run(backup, live)`` with {label: {pk: fields}}: what the restore inserts, and the counts it reports."""
    def run(backup, live):
        (tmp_path / "tenant").mkdir(exist_ok=True)
        (tmp_path / "manifest.json").write_text(json.dumps({"scope": "makerspace", "makerspace_id": 1}))
        for label, rows in backup.items():
            (tmp_path / "tenant" / file_name(label)).write_text(
                json.dumps([{"pk": pk, "fields": fields} for pk, fields in rows.items()]))
        archive = SpaceArchive(tmp_path)

        def matches(pk, fields, only):
            for name, wanted in only.children:
                name, _, how = name.partition("__")
                value = pk if name == "pk" else fields[name.removesuffix("_id")]
                if {"": value == wanted, "in": how == "in" and value in wanted,
                        "isnull": how == "isnull" and (value is None) == wanted}[how] is False:
                    return False
            return True

        monkeypatch.setattr(withdrawals, "stored_rows", lambda label, _space, only: {
            pk: {"pk": pk, "fields": fields} for pk, fields in live.get(label, {}).items() if matches(pk, fields, only)})
        monkeypatch.setattr(withdrawals, "live_queryset", lambda label, _space: SimpleNamespace(
            filter=lambda pk__in: [SimpleNamespace(pk=pk, value=live[label][pk]["value"].removeprefix("sealed:"))
                                   for pk in pk__in]))
        for _look in range(2):  # the preview and the restore may read the same archive
            found = StaleRows()
            withdrawals.keep_withdrawals(SPACE, archive, found)
            answers.keep_answers(SPACE, archive, found)
            walk = skips.ArchiveSkips(stale=found)
            walk._unavailable_users = set()
            back = {label: {} for label in backup}
            for label in backup:
                for record in archive.rows(label):
                    admitted = walk.admit(apps.get_model(label), record)
                    if admitted:
                        back[label][int(record["pk"])] = admitted["fields"]
        return back, {row["label"]: row["count"] for row in found.report()["withdrawals_kept"]}, found
    return run


def _photo(key):
    return dict(photo_object_key=key, photo_content_type="image/png", photo_size_bytes=9, photo_consent_at=THEN,
                photo_consent_version="1") if key else {}


def test_a_removed_face_photo_stays_removed_and_a_changed_one_stays_changed(restore):
    old = {pk: _row(CARD, membership=pk, **_photo("cards/old.png"), verify_show_name=True, verify_show_photo=True,
                    verify_consent_at=THEN) for pk in (1, 2, 3)}
    old[4] = _row(CARD, membership=4)
    back, counts, _found = restore({CARD: old}, {CARD: {
        1: _row(CARD, membership=1), 2: {**old[2], **_photo("cards/new.png")}, 3: old[3],
        4: {**old[4], **_photo("cards/first.png")}}})
    rows = back[CARD]
    assert [rows[pk]["photo_object_key"] for pk in (1, 2, 3, 4)] == ["", "cards/new.png", "cards/old.png", ""]
    assert (rows[1]["photo_consent_at"], rows[1]["photo_size_bytes"], rows[1]["photo_content_type"]) == (None, None, "")
    assert (rows[1]["verify_show_name"], rows[1]["verify_show_photo"], rows[1]["verify_consent_at"]) == (False, False, None)
    assert rows[3] == old[3] and rows[4] == old[4]
    assert counts == {CARD: 2}


def test_a_withdrawn_consent_stays_withdrawn_and_a_new_one_is_asked_again(restore):
    open_, ended = _row(CONSENT, purpose="news", given_at=THEN), _row(CONSENT, purpose="news", given_at=THEN, withdrawn_at=NOW)
    back, counts, _found = restore({CONSENT: {1: open_, 2: open_, 3: ended}}, {CONSENT: {1: ended, 2: open_, 3: open_}})
    assert [back[CONSENT][pk]["withdrawn_at"] for pk in (1, 2, 3)] == [NOW, None, NOW]
    assert counts == {CONSENT: 1}


@pytest.mark.parametrize("label, before, after", [
    ("makerspaces.GuardianConsent", {"revoked_at": None}, {"revoked_at": NOW, "revoked_by": 7}),
    ("makerspaces.MinorProfile", {"guardian_user": 4}, {"guardian_user": None}),
    ("makerspaces.MemberProfile", {"public_visible": True, "show_loans": True, "bio": "Hello", "public_consented_at": THEN},
     {"public_visible": False, "show_loans": False, "bio": "", "public_consented_at": None}),
    ("makerspaces.MemberProject", {"public_visible": True}, {"public_visible": False}),
    ("maintenance.TechnicianContact", {"telegram_opted_in_at": THEN, "telegram_chat_id": "sealed"},
     {"telegram_opted_in_at": None, "telegram_chat_id": ""}),
    ("notifications.MemberNotificationPreference", {"enabled": True}, {"enabled": False}),
    ("notifications.NotificationPreference", {"channels": ["sms", "email"], "email_fallback": True},
     {"channels": [], "email_fallback": False}),
    ("presence.PresencePreference", {"hide_on_display": False}, {"hide_on_display": True}),
    ("presence.PresenceSession", {"hide_on_display": False}, {"hide_on_display": True}),
    ("events.EventMemberPresentation",
     {"selected_profile": 3, "selected_membership": 4, "print_photo_consent": True, "public_card_consent": True,
      "public_card_scopes": ["agenda", "team"], "version": 1},
     {"selected_profile": 3, "selected_membership": 4, "print_photo_consent": False, "public_card_consent": True,
      "public_card_scopes": ["team"], "version": 2}),
    ("events.EventCrewMember", {"show_publicly": True, "dietary": "sealed"}, {"show_publicly": False, "dietary": ""}),
    ("events.EventRoleAssignment", {"display_on_page": True}, {"display_on_page": False}),
    ("events.EventAttendanceCertificate", {"holder_name_public": True}, {"holder_name_public": False}),
    ("events.HackathonFinderProfile", {"opted_in": True, "intro": "Hi", "version": 1},
     {"opted_in": False, "intro": "", "version": 2}),
    ("events.ParticipantSponsorResumeConsent", {"state": "granted", "revoked_at": None, "consent_revision": 1},
     {"state": "revoked", "revoked_at": NOW, "consent_revision": 2}),
    ("events.HackathonApplication", {"optional_consents": {"mlh_data_sharing": {"accepted": True, "at": THEN}}},
     {"optional_consents": {"mlh_data_sharing": {"accepted": False, "at": NOW}}}),
    ("events.SubmissionLink", {"public_requested": True}, {"public_requested": False}),
    ("operations.SavedView", {"shared": True}, {"shared": False}),
    (IDCARD, {"name": "sealed", "email": "sealed", "email_digest": "d", "status": "approved"},
     {"name": "", "email": "", "email_digest": "", "status": "revoked", "revoked_at": NOW}),
])
def test_what_was_switched_off_or_erased_stays_so(restore, label, before, after):
    old, new = _row(label, **before), _row(label, **before) | after
    back, counts, _found = restore({label: {1: old, 2: old}}, {label: {1: new, 2: old}})
    assert {name: back[label][1][name] for name in after} == after
    assert back[label][2] == old
    assert counts == {label: 1}


def test_a_stopped_renewal_stays_stopped_and_one_begun_again_follows_the_backup(restore):
    on, stopped = _row(MEMBER, user=5), _row(MEMBER, user=5, renewal_cancelled_at=NOW)
    back, counts, _found = restore({MEMBER: {1: on, 2: on, 3: stopped}}, {MEMBER: {1: stopped, 2: on, 3: on}})
    assert [back[MEMBER][pk]["renewal_cancelled_at"] for pk in (1, 2, 3)] == [NOW, None, NOW]
    assert back[MEMBER][1]["status"] == "active"
    assert counts == {MEMBER: 1}


def test_somebody_who_left_the_crew_is_not_named_in_public_again(restore):
    label = "events.EventCrewMember"
    old = _row(label, state="approved", show_publicly=True)
    back, _counts, _found = restore({label: {1: old}}, {label: {1: {**old, "state": "withdrawn"}}})
    assert (back[label][1]["state"], back[label][1]["show_publicly"]) == ("approved", False)


def test_a_presentation_without_its_photo_keeps_no_consent():
    label = "events.EventMemberPresentation"
    row = _row(label, selected_profile=None, selected_membership=4, print_photo_consent=True, public_card_scopes=["team"])
    fields = skips.ArchiveSkips().admit(apps.get_model(label), {"pk": 1, "fields": row})["fields"]
    assert (fields["selected_membership"], fields["print_photo_consent"], fields["public_card_scopes"]) == (None, False, [])


def test_an_opt_out_made_since_stays_unless_the_backup_has_the_same_one(restore):
    label = "makerspaces.MembershipSummaryOptOut"
    old = {1: _row(label, makerspace=1, user=5)}
    back, counts, _found = restore({label: old}, {label: {
        8: _row(label, makerspace=1, user=5), 9: _row(label, makerspace=1, user=6)}})
    assert {pk: row["user"] for pk, row in back[label].items()} == {1: 5, 9: 6}
    assert counts == {label: 1}


def test_every_word_of_the_messaging_ledger_stays(restore):
    label = "integrations.MessagingConsent"
    said = {1: _row(label, user=5, channel="sms", action="opted_in"), 2: _row(label, user=5, channel="sms", action="opted_out")}
    back, _counts, _found = restore({label: {1: said[1]}}, {label: said})
    assert [row["action"] for _pk, row in sorted(back[label].items())] == ["opted_in", "opted_out"]


def test_a_preference_set_again_under_another_id_counts(restore):
    label = "notifications.MemberNotificationPreference"
    same = dict(makerspace=1, user=5, feature="events", channel="email")
    back, _counts, _found = restore({label: {1: _row(label, **same, enabled=True)}},
                                    {label: {7: _row(label, **same, enabled=False)}})
    assert {pk: row["enabled"] for pk, row in back[label].items()} == {1: False}


def test_a_withdrawn_answer_stays_withdrawn(restore):
    def answer(key, value):
        return _row(ANSWER, makerspace=1, membership=4, question_key=key, value=value)

    back, counts, _found = restore(
        {ANSWER: {1: answer("diet", "sealed:\"vegan\""), 2: answer("size", "sealed:\"M\"")}},
        {ANSWER: {1: answer("diet", "sealed:null"), 2: answer("size", "sealed:\"L\""), 3: answer("school", "sealed:null")}})
    assert {pk: row["value"] for pk, row in back[ANSWER].items()} == {1: "sealed:null", 2: "sealed:\"M\"", 3: "sealed:null"}
    assert counts == {ANSWER: 2}


def test_a_deleted_resume_stays_deleted_with_its_clean_up(restore):
    label, work = choices.RESUME, choices.RESUME_WORK
    old, done = _row(label, member=5, state="ready"), _row(work, participant_asset=1, state="verify_absence")
    back, counts, _found = restore({label: {1: old}, work: {1: done}}, {
        label: {1: {**old, "state": "deleting", "expired_at": NOW}}, work: {1: {**done, "state": "pending"}}})
    assert (back[label][1]["state"], back[label][1]["expired_at"], back[work][1]["state"]) == ("deleting", NOW, "pending")
    assert counts == {label: 1}


def test_one_file_taken_out_of_the_gallery_stays_out_with_its_history(restore):
    team, item, history = choices.GALLERY, choices.GALLERY_ITEM, "events.GalleryConsentRevision"
    first, second = _row(history, consent=1, revision=1), _row(history, consent=1, revision=2, action="withdrawn")
    old = {team: {1: _row(team, metadata_public=True, version=1)}, item: {5: _row(item, consent=1, active=True)},
           history: {1: first}}
    back, _counts, _found = restore(old, {team: {1: {**old[team][1], "version": 2}},
                                          item: {5: {**old[item][5], "active": False}}, history: {1: first, 2: second}})
    assert (back[team][1]["metadata_public"], back[team][1]["version"], back[item][5]["active"]) == (True, 2, False)
    assert back[history] == {1: first, 2: second}


def test_an_erased_membership_comes_back_ended_and_is_emptied_again(restore):
    member = _row(MEMBER, status="active", user=5)
    left = {**member, "status": "revoked", "revoked_at": NOW}
    asked, approved = _row(ERASURE, membership=1), _row(ERASURE, membership=1, status="approved", decided_at=NOW)
    long_ago = _row(ERASURE, membership=2, status="approved", decided_at=THEN)
    back, counts, found = restore(
        {ERASURE: {1: asked, 2: long_ago}, MEMBER: {1: member, 2: member, 3: member},
         CARD: {1: _row(CARD, membership=1, printed_name="sealed")}},
        {ERASURE: {1: approved, 2: long_ago, 9: {**approved, "membership": 3}}, MEMBER: {1: left, 2: member, 3: left},
         CARD: {1: _row(CARD, membership=1, revoked_at=NOW, revoked_reason="membership_revoked")}})
    assert found.erased_memberships == {1, 3}, "an erasure the backup already knew is not done again"
    assert {pk: row["status"] for pk, row in back[MEMBER].items()} == {1: "revoked", 2: "active", 3: "revoked"}
    assert {pk: row["status"] for pk, row in back[ERASURE].items()} == {1: "approved", 2: "approved", 9: "approved"}
    assert (back[CARD][1]["printed_name"], back[CARD][1]["revoked_at"]) == ("", NOW)
    assert counts == {ERASURE: 2, MEMBER: 2}


def test_a_guest_erased_since_the_backup_is_scrubbed_again(restore, monkeypatch):
    from types import SimpleNamespace

    from apps.backup import space_restore_withdrawals as withdrawals
    asked = _row(ERASURE, holder=7)
    known = _row(ERASURE, holder=8, status="approved", decided_at=THEN)
    approved = {**asked, "status": "approved", "decided_at": NOW}
    _back, counts, found = restore({ERASURE: {1: asked, 2: known}, MEMBER: {}}, {ERASURE: {1: approved, 2: known}, MEMBER: {}})
    assert (found.erased_guests, found.erased_memberships, counts) == ({7}, set(), {ERASURE: 1})
    scrubbed = []
    monkeypatch.setattr("apps.makerspaces.guest_erasure.scrub_guests", lambda space_id, ids: scrubbed.append((space_id, ids)))
    withdrawals.erase_again(SimpleNamespace(pk=4), set(), found.erased_guests)
    assert scrubbed == [(4, {7})]


def test_a_document_the_applicant_took_back_stays_away_and_no_answer_names_it(restore):
    ask, file = answers.REQUEST, answers.FILE
    asked = _row(ask, user=5, state="requested", application_answers="sealed:with-1", application_schema={"v": 1})
    sent = _row(file, owner=5, request=1, state="attached", object_key="application-files/1/a")
    kept = {**sent, "request": 2, "object_key": "application-files/1/b"}
    waiting = {**sent, "request": None, "state": "ready", "object_key": "application-files/1/c"}
    later = {**sent, "object_key": "application-files/1/d"}
    back, counts, _found = restore(
        {ask: {1: asked, 2: asked, 3: asked}, file: {1: sent, 2: kept, 3: {**sent, "request": 3}, 4: waiting, 5: sent}},
        {ask: {1: {**asked, "application_answers": "sealed:with-4-6", "application_schema": {"v": 2}},
               2: {**asked, "application_answers": "sealed:other"}},
         file: {1: {**sent, "state": "deleting"}, 2: kept, 4: {**waiting, "request": 1, "state": "attached"}, 6: later}})
    assert set(back[file]) == {2, 3, 4, 6}  # 1 is being deleted, 5 is gone; 3 belongs to an application that is gone
    assert (back[file][4]["request"], back[file][4]["state"]) == (1, "attached")
    assert (back[ask][1]["application_answers"], back[ask][1]["application_schema"]) == ("sealed:with-4-6", {"v": 2})
    assert back[ask][2] == asked and back[ask][3] == asked
    assert counts == {file: 2}


def test_the_report_holds_counts_only(restore):
    _back, _counts, found = restore({CARD: {1: _row(CARD, membership=1, **_photo("cards/ann.png"))}},
                                    {CARD: {1: _row(CARD, membership=1)}})
    assert [set(row) for row in found.report()["withdrawals_kept"]] == [{"label", "name", "count"}]
    assert "ann" not in json.dumps(found.report())


def test_a_public_address_follows_its_person_and_a_space_its_backup(restore):
    label = "makerspaces.PublicHandle"

    def handle(name, **owner):
        return _row(label, handle=name, **owner)

    back, counts, _found = restore(
        {label: {1: handle("ann", user=5), 2: handle("ben", user=6), 3: handle("old-lab", makerspace=1)}},
        {label: {1: handle("anna", user=5), 3: handle("new-lab", makerspace=1), 4: handle("cara", user=7)}})
    assert {pk: row["handle"] for pk, row in back[label].items()} == {1: "anna", 3: "old-lab", 4: "cara"}
    assert counts == {label: 3}


def test_nothing_changes_for_a_type_the_backup_does_not_have(restore):
    assert restore({CARD: {}}, {"makerspaces.MembershipSummaryOptOut": {1: _row("makerspaces.MembershipSummaryOptOut", user=5)}})[1] == {}


def test_that_a_person_was_told_of_a_request_is_not_undone_by_a_restore():
    from apps.backup.space_restore_choices import ERASURE, LIVE_DECIDES
    from apps.backup.space_restore_withdrawals import stricter
    same = dict.fromkeys(("member_note", "decision_note", "decided_by", "decided_at"))
    live = {**same, "status": "requested", "told_at": "yesterday", "told_by": "sms"}
    assert stricter(LIVE_DECIDES[ERASURE], live, {**same, "status": "requested"}) == {"told_at": "yesterday", "told_by": "sms"}
    assert stricter(LIVE_DECIDES[ERASURE], live, live) == {}
