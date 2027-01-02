"""What a dump leaves out about a person who travels only as an empty stub (the catalogue's "stub-linked" rules).

The rows that account for hardware stay as they are: loans, evidence, audit. A row here either goes, or stays without
the words about the person, in the form the app itself leaves when an account is erased (`card_designs.erasure`).
"""

from copy import deepcopy
from types import MappingProxyType

ROWS_LEFT_OUT = {
    "events.AdmissionStageReviewer": "reviewer_id",
    "events.EventCrewMember": "member_id",
    "makerspaces.PublicHandle": "user_id",
}
_NO_PHOTO = {"photo_object_key": "", "photo_content_type": "", "photo_size_bytes": None, "photo_consent_at": None,
             "photo_consent_version": ""}
BLANKED = {
    "makerspaces.MemberCard": {
        **_NO_PHOTO, "printed_name": "", "photo_consent_locale": "", "photo_review_state": "none",
        "photo_review_note": "", "photo_reviewed_at": None, "photo_reprint_needed": False,
        "photo_reprint_marked_at": None},
    "id_programmes.IdProgrammeCard": {**_NO_PHOTO, "name": "", "email": "", "answers": "", "status_reason": ""},
    "events.EventIdCard": {**_NO_PHOTO, "printed_name": "", "revoked_reason": ""},
    "card_designs.CardPhotoRequest": {"reason": ""},
}


def leave_out_stub_content(rows, stubs, stub_memberships):
    """Change `rows` (label -> raw rows) in place."""
    for label, holder in ROWS_LEFT_OUT.items():
        if label in rows:
            rows[label] = tuple(row for row in rows[label] if row.get(holder) not in stubs)
    registrations = {row["id"] for row in rows.get("events.EventRegistration", ()) if row.get("member_id") in stubs}
    cards = {
        "makerspaces.MemberCard": lambda row: row["membership_id"] in stub_memberships,
        "id_programmes.IdProgrammeCard": lambda row: row["user_id"] in stubs,
        "events.EventIdCard": lambda row: row["person_id"] in stubs or row.get("registration_id") in registrations,
    }
    blanked = {label: {row["id"] for row in rows.get(label, ()) if theirs(row)} for label, theirs in cards.items()}
    blanked["card_designs.CardPhotoRequest"] = {
        row["id"] for row in rows.get("card_designs.CardPhotoRequest", ())
        if row["member_card_id"] in blanked["makerspaces.MemberCard"]
        or row["programme_card_id"] in blanked["id_programmes.IdProgrammeCard"]
        or row["event_card_id"] in blanked["events.EventIdCard"]}
    for label, ids in blanked.items():
        if ids:
            rows[label] = tuple(_without(row, BLANKED[label]) if row["id"] in ids else row for row in rows[label])
    if "events.EventPage" in rows:
        profiles = {row["id"] for row in rows.get("makerspaces.MemberProfile", ())}
        rows["events.EventPage"] = tuple(_without_people(row, profiles) for row in rows["events.EventPage"])


def _without_people(page, profiles):
    """The team sections of a page name only the profiles that travel; an import leaves the others out as well."""
    document = deepcopy(page["editorial_document"])
    for section in (document or {}).get("sections", ()):
        if section["type"] == "team":
            section["payload"]["entries"] = [entry for entry in section["payload"]["entries"]
                                             if entry["kind"] != "member" or entry["profile_id"] in profiles]
    return MappingProxyType({**page, "editorial_document": document})


def _without(row, blank):
    return MappingProxyType({**row, **{name: value for name, value in blank.items() if name in row}})
