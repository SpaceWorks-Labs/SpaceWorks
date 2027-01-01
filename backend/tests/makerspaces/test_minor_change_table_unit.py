"""screens-07 r5 (decision 2324), database-free: who changes what about a minor's guardian, with which answer, and what
happens to the consent, the connected account and the mail. Consent: "stays", "online ends" (only what the account
signed; a desk signature stays) or "ends" (every live one). Account: "none", "stays" or "leaves"."""
import json
from pathlib import Path

import pytest
from rest_framework.exceptions import ValidationError

from apps.makerspaces import guardian_change
from tests.makerspaces.test_minor_edit_keeps_guardian_unit import LINKED, SAVED, _account, _profile, world  # noqa: F401

SPELLINGS = json.loads((Path(__file__).resolve().parents[3] / "frontend/src/features/community/staff/phoneSpellings.test.json"
                        ).read_text(encoding="utf-8"))
NAMED = {"guardian_name": "Pat Yong"}
MAIL_ONLY = {"guardian_name": "", "guardian_phone": ""}
PHONE_ONLY = {"guardian_name": "", "guardian_email": ""}
NOBODY = {"guardian_name": "", "guardian_email": "", "guardian_phone": ""}
NAME, MAIL, PHONE = {"guardian_name": "Pat Young"}, {"guardian_email": "pat.l@example.org"}, {"guardian_phone": "+1 555 0199"}
SAME, OTHER = "correction", "another_person"

TABLE = [
    # who is on record, what staff change, their answer: consent, account, was the new address asked, written down
    ("name corrected", NAMED, NAME, SAME, "stays", "none", False, ["name"]),
    ("name, another person", NAMED, NAME, OTHER, "ends", "none", False, None),
    ("name, no answer", NAMED, NAME, None, "ends", "none", False, None),
    ("e-mail corrected", NAMED, MAIL, SAME, "stays", "none", True, ["email"]),
    ("e-mail, another person", NAMED, MAIL, OTHER, "ends", "none", True, None),
    ("e-mail, no answer", NAMED, MAIL, None, "ends", "none", True, None),
    ("phone corrected", NAMED, PHONE, SAME, "stays", "none", False, ["phone"]),
    ("phone, another person", NAMED, PHONE, OTHER, "ends", "none", False, None),
    ("phone, no answer", NAMED, PHONE, None, "ends", "none", False, None),
    ("everything corrected at once", NAMED, {**NAME, **MAIL, **PHONE}, SAME, "stays", "none", True, ["name", "email", "phone"]),
    ("the same details written otherwise", NAMED, {"guardian_name": "pat yong", "guardian_phone": "001 (555) 01-00"}, None, "stays", "none", False, None),
    ("the same phone in Arabic digits", NAMED, {"guardian_phone": "٠٠١ ٥٥٥ ٠١٠٠"}, None, "stays", "none", False, None),
    # with a connected account
    ("connected: name corrected", {**LINKED, **NAMED}, NAME, SAME, "stays", "stays", False, ["name"]),
    ("connected: name, no answer", {**LINKED, **NAMED}, NAME, None, "ends", "leaves", False, None),
    ("connected: name, another person", {**LINKED, **NAMED}, NAME, OTHER, "ends", "leaves", False, None),
    ("connected: phone corrected", LINKED, PHONE, SAME, "stays", "stays", False, ["phone"]),
    ("connected: phone, no answer", LINKED, PHONE, None, "ends", "stays", False, None),
    ("connected: e-mail corrected", LINKED, MAIL, SAME, "online ends", "leaves", True, ["email"]),
    ("connected: name and e-mail corrected", {**LINKED, **NAMED}, {**NAME, **MAIL}, SAME, "online ends", "leaves", True, ["name", "email"]),
    ("connected: e-mail, another person", LINKED, MAIL, OTHER, "ends", "leaves", True, None),
    ("connected: e-mail, no answer", LINKED, MAIL, None, "refused", "stays", False, None),
    ("connected: the account's own address", {**LINKED, "guardian_email": "old@example.org"}, {"guardian_email": "pat@example.org"}, None, "stays", "stays", True, None),
    ("connected: the account's own name", LINKED, {"guardian_name": "Ada Account"}, None, "stays", "stays", False, None),
    # a guardian recorded without a name, or nobody
    ("only an e-mail: a name is added, same person", MAIL_ONLY, NAME, SAME, "stays", "none", False, ["name"]),
    ("only an e-mail: a name is added, no answer", MAIL_ONLY, NAME, None, "ends", "none", False, None),
    ("only an e-mail: corrected", MAIL_ONLY, MAIL, SAME, "stays", "none", True, ["email"]),
    ("only an e-mail: replaced, no answer", MAIL_ONLY, MAIL, None, "ends", "none", True, None),
    ("only a phone: a name is added, same person", PHONE_ONLY, NAME, SAME, "stays", "none", False, ["name"]),
    ("only a phone: a name is added, no answer", PHONE_ONLY, NAME, None, "ends", "none", False, None),
    ("nobody: a name is added", NOBODY, NAME, None, "ends", "none", False, None),
    ("nobody: a phone is added, no answer", NOBODY, PHONE, None, "ends", "none", False, None),
    ("a phone is filled in, same person", {**NAMED, "guardian_phone": ""}, PHONE, SAME, "stays", "none", False, ["phone"]),
    ("a phone is filled in, no answer", {**NAMED, "guardian_phone": ""}, PHONE, None, "ends", "none", False, None),
    ("connected: a phone is filled in, no answer", {**LINKED, "guardian_phone": ""}, PHONE, None, "ends", "stays", False, None),
    ("only the birth date", NAMED, {"date_of_birth": "2014-03-01"}, None, "stays", "none", False, None),
]


@pytest.mark.parametrize("again", [False, True], ids=["recorded", "no-longer-a-minor"])
@pytest.mark.parametrize("on_record, changed, answer, consent, account, mailed, written", [row[1:] for row in TABLE],
                         ids=[row[0] for row in TABLE])
def test_who_changes_what(world, on_record, changed, answer, consent, account, mailed, written, again):  # noqa: F811
    world.profile = _profile(**on_record, cleared_at=SAVED if again else None)
    save = {**changed, **({"date_of_birth": "2014-03-01"} if again else {}), "guardian_change": answer,
            "record_version": guardian_change.record_version(world.profile)}
    if consent == "refused":
        with pytest.raises(ValidationError):
            world.save(**save)
        assert world.audited == [] and world.profile.guardian_user_id == 5
        return
    world.save(**save)
    scope = [row.get("method") for row in world.signed]
    assert {"stays": [], "ends": [None], "online ends": ["guardian_account"]}[consent] == scope
    assert world.profile.guardian_user_id == (5 if account == "stays" else None)
    if not again:  # recording somebody again mails the address anew, like a new record
        assert world.mailed == ([world.profile.guardian_email] if mailed else [])
    notes = [meta for action, meta in zip(world.audited, world.metas) if action == "membership.minor_guardian_corrected"]
    assert [note["changed"] for note in notes] == ([written] if written else [])
    typed = [value for value in changed.values()]
    assert not [value for value in typed if value in str(notes)]  # kinds only, never a name or an address


def test_the_note_says_which_details_there_were_before_and_after(world):  # noqa: F811
    world.profile = _profile(**PHONE_ONLY)
    world.save(guardian_name="Pat Young", guardian_change=SAME)
    note = world.metas[world.audited.index("membership.minor_guardian_corrected")]
    assert note == {"changed": ["name"], "kinds_before": ["phone"], "kinds_after": ["name", "phone"]}


def test_another_account_is_another_person_whatever_the_answer(world):  # noqa: F811
    world.profile = _profile(**LINKED)
    world.save(guardian_user=_account(8, "Lee Other", "lee@example.org"), guardian_change=SAME)
    assert world.profile.guardian_user_id == 8 and world.revoked == [1]
    assert "membership.minor_guardian_corrected" not in world.audited


# screens-07 r6 F1: several saves in a row. The consent was signed by "Pat Young"; each step is (what staff add or change,
# their answer), and the last column is the number of the step that ends the consent, or None.
SIGNER = {"guardian_name": " pat young "}
STEPS = [
    ("phone, e-mail, name: never answered", PHONE_ONLY, [(MAIL, None), ({"guardian_name": "Lee Other"}, None)], 1),
    ("phone, e-mail, name: only the name unanswered", PHONE_ONLY, [(MAIL, SAME), ({"guardian_name": "Lee Other"}, None)], 2),
    ("phone, e-mail, name: same person", PHONE_ONLY, [(MAIL, SAME), ({"guardian_name": "Patricia Young"}, SAME)], None),
    ("phone, e-mail, name as signed", PHONE_ONLY, [(MAIL, SAME), (SIGNER, None)], None),
    ("nobody, phone, e-mail, name: never answered", NOBODY, [(PHONE, None), (MAIL, None), ({"guardian_name": "Lee Other"}, None)], 1),
    ("nobody, phone, e-mail, name: only the name unanswered", NOBODY, [(PHONE, SAME), (MAIL, SAME), ({"guardian_name": "Lee Other"}, None)], 3),
    ("nobody, phone, e-mail, name: same person", NOBODY, [(PHONE, SAME), (MAIL, SAME), ({"guardian_name": "Patricia Young"}, SAME)], None),
    ("nobody, name as signed, phone, e-mail", NOBODY, [(SIGNER, None), (PHONE, SAME), (MAIL, SAME)], None),
    ("another number after the name as signed", PHONE_ONLY, [(SIGNER, None), (PHONE, None)], 2),
    ("contact taken away, then another one", {"guardian_name": "Pat Young", "guardian_email": ""},
     [({"guardian_name": "Pat Young", "guardian_phone": ""}, None), (MAIL, None)], 2),
    ("corrected name, then a contact", {"guardian_name": "Pat Yong", "guardian_email": "", "guardian_phone": ""}, [(SIGNER, SAME), (MAIL, SAME), (PHONE, OTHER)], 3),
    ("another name on record, then the name as signed", {"guardian_name": "Lee Other"}, [(SIGNER, None)], 1),
    ("another name on record, then the name as signed, same person", {"guardian_name": "Lee Other"}, [(SIGNER, SAME)], None),
]


@pytest.mark.parametrize("on_record, steps, ends_at", [row[1:] for row in STEPS], ids=[row[0] for row in STEPS])
def test_small_steps_never_pass_the_consent_to_somebody_else(world, on_record, steps, ends_at):  # noqa: F811
    world.signer = "Pat Young"
    world.profile = _profile(**on_record)
    for number, (changed, answer) in enumerate(steps, start=1):
        world.save(**changed, guardian_change=answer, record_version=guardian_change.record_version(world.profile))
        assert bool(world.revoked) == (ends_at is not None and number >= ends_at), number


def test_before_anybody_signed_an_added_detail_asks_nothing(world):  # noqa: F811
    world.signer, world.profile = None, _profile(**PHONE_ONLY)
    world.save(**MAIL)
    world.save(guardian_name="Lee Other")
    assert world.signed == [] and world.profile.guardian_name == "Lee Other"


@pytest.mark.parametrize("current, names, signer", [
    (None, ["Pat Young"], None), (object(), ["Pat Young"], "Pat Young"), (object(), [" Pat Young", "pat young "], "Pat Young"),
    (object(), ["Pat Young", "Lee Other"], "")], ids=["no-current-consent", "one", "signed-twice", "two-people"])
def test_who_signed_the_consents_on_file(monkeypatch, current, names, signer):
    from types import SimpleNamespace
    from apps.makerspaces import minors
    monkeypatch.setattr(minors, "current_consent", lambda profile, *_rest: current)
    monkeypatch.setattr(guardian_change, "GuardianConsent", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda **kw: [SimpleNamespace(signed_name=name) for name in names])))
    assert guardian_change.signed_by(_profile()) == signer


# screens-07 r7 F1: the dialog was opened before anybody signed, so it did not ask.
@pytest.mark.parametrize("added", [PHONE, MAIL, NAME], ids=["phone", "e-mail", "name"])
def test_a_consent_signed_meanwhile_is_seen_before_a_save_can_end_it(world, added):  # noqa: F811
    world.signer, world.profile = None, _profile(**NOBODY)
    opened = guardian_change.record_version(world.profile)
    world.signer = "Pat Signer"
    with pytest.raises(guardian_change.RecordChanged) as refused:
        world.save(**added, record_version=opened)
    assert refused.value.error_code == "stale_minor_version" and (world.revoked, world.audited, world.mailed) == ([], [], [])
    world.save(**added, guardian_change=SAME, record_version=guardian_change.record_version(world.profile))
    assert world.revoked == []


# screens-07 r8 F2: the dialog reads the same file (dialled.test.ts), so both sides see the same number.
@pytest.mark.parametrize("spelling", SPELLINGS, ids=[row["typed"] or "blank" for row in SPELLINGS])
def test_a_phone_is_the_same_number_in_any_digits(spelling):
    assert guardian_change._dialled(spelling["typed"]) == spelling["digits"]
