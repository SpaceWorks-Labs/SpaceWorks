"""Answers and documents a person changed after the backup stay as they are now (decision 2348, aud-security r7/r8).

Answers are sealed for their own row, so the live value goes back under the same id as it is stored: nothing here is
decrypted, compared by content or shown. Whether the person changed them is read from what the change left behind: the
audit log, the source and time of a row, a new revision, a document that is gone. Without such a sign the backup decides,
as for a hackathon project (the team's), event feedback and a quiz attempt; the preview says so.
"""

from django.db.models import Q
from django.utils.dateparse import parse_datetime

from . import space_restore_acts as log
from . import space_restore_withdrawals as stored

ANSWER, REGISTRATION = stored.ANSWER, "events.EventRegistration"
APPLICATION, ROLE = "events.HackathonApplication", "events.EventRoleAssignment"
DERIVED = "events.EventAnswerDerivation"
RESPONSE, RESPONSE_REVISION = "events.StageFormResponse", "events.StageFormResponseRevision"
BY_THE_MEMBER = ("member", "renewal", "request")  # MemberAnswer.source; "staff" is the other one
REQUEST, FILE = "makerspaces.MembershipRequest", "makerspaces.MembershipApplicationFile"
ATTACHED = "attached"


def keep_answers(makerspace, archive, found):
    since = parse_datetime(str(archive.manifest.get("snapshot_at", "")))
    _applications(makerspace, archive, found, since)
    if since is None:
        return  # nobody can say what came after the backup
    _member_answers(makerspace, archive, found, since)
    places = _edited(makerspace, archive, found, REGISTRATION, ("event.registration_answers_edited",),
                     ("custom_answers", "version"), since)
    roles = _edited(makerspace, archive, found, ROLE, ("event.programme.role.edit", "event.programme.role.submit"),
                    ("answers", "form_schema_version", "version"), since)
    _derived(makerspace, archive, found, {
        "registration": places, "application": _hackathon(makerspace, archive, found, since), "role_assignment": roles})
    _stage_forms(makerspace, archive, found)


def _last_editor(makerspace, label, actions, since):
    return {int(row["target_id"]): row["actor_id"] for row in log.acts(makerspace.pk, label, actions, since=since)
            if row["target_id"].isdigit()}


def _edited(makerspace, archive, found, label, actions, names, since):
    """Rows of ``member`` whose answers they were the last to change; returns their ids."""
    if not archive.carries(label):
        return set()
    before, editors = stored._written(archive, label), _last_editor(makerspace, label, actions, since)
    pks = before.keys() & editors.keys()
    live = stored.stored_rows(label, makerspace.pk, Q(pk__in=list(pks))) if pks else {}
    # A ticket passed on since holds the answers of somebody else: they never go back to the first holder.
    mine = {pk for pk, record in live.items() if record["fields"]["member"] == before[pk]["member"]
            and log.same_person(editors[pk], record["fields"]["member"])}
    for pk in mine:
        stored._keep(found, label, pk, {name: live[pk]["fields"][name] for name in names})
    return mine


def _hackathon(makerspace, archive, found, since):
    """Only the applicant's own saving writes ``answers_changed_at``."""
    if not archive.carries(APPLICATION):
        return set()
    before = stored._written(archive, APPLICATION)
    live = stored.stored_rows(APPLICATION, makerspace.pk, Q(pk__in=list(before), answers_changed_at__gt=since)) if before else {}
    for pk, record in live.items():
        stored._keep(found, APPLICATION, pk, {name: record["fields"][name] for name in (
            "answers_snapshot", "profile_snapshot", "admission_draft", "form_schema_version", "form_revision",
            "answers_changed_at", "answer_event_date_revision", "answer_as_of_date", "version")})
    return set(live)


def _derived(makerspace, archive, found, subjects):
    """The sealed birth dates that such answers refer to by number come from the same side as the answers."""
    if not archive.carries(DERIVED) or not any(subjects.values()):
        return
    before, kept = stored._written(archive, DERIVED), []
    for link, pks in subjects.items():
        live = stored.stored_rows(DERIVED, makerspace.pk, Q(**{f"{link}_id__in": list(pks)})) if pks else {}
        gone = {pk for pk, row in before.items() if row[link] in pks} - live.keys()
        found.left_out[DERIVED] = found.left_out.get(DERIVED, set()) | gone
        for pk, record in live.items():
            if pk in before:
                found.changes[DERIVED].setdefault(pk, {}).update(record["fields"])
            else:
                kept.append(record)
    archive.keep_live(DERIVED, kept)


def _stage_forms(makerspace, archive, found):
    """A stage form sent again leaves a revision with its sender. Another version of the form follows the backup."""
    if not archive.carries(RESPONSE) or not archive.carries(RESPONSE_REVISION):
        return
    before, old = stored._written(archive, RESPONSE), stored._written(archive, RESPONSE_REVISION)
    live = stored.stored_rows(RESPONSE, makerspace.pk, Q(pk__in=list(before), state="submitted")) if before else {}
    live = {pk: record for pk, record in live.items() if before[pk]["state"] == "submitted"
            and record["fields"]["form_revision"] == before[pk]["form_revision"]
            and record["fields"]["current_submitted_revision"] not in {None, *old}}
    sent = stored.stored_rows(RESPONSE_REVISION, makerspace.pk, Q(response_id__in=list(live))) if live else {}
    mine = {pk for pk, record in live.items() if log.same_person(
        sent[record["fields"]["current_submitted_revision"]]["fields"]["submitted_by"], record["fields"]["owner_member"])}
    for pk in mine:
        stored._keep(found, RESPONSE, pk, {name: live[pk]["fields"][name] for name in (
            "answers_snapshot", "current_submitted_revision", "submitted_at", "answer_event_date_revision", "version")})
    archive.keep_live(RESPONSE_REVISION, [
        record for pk, record in sent.items() if pk not in old and record["fields"]["response"] in mine])


def _member_answers(makerspace, archive, found, since):
    """Answers the member gave their space. A withdrawn one is kept already (``_withdrawn_answers``)."""
    if not archive.carries(ANSWER):
        return
    before = stored._written(archive, ANSWER)
    asked = {(row["membership"], row["question_key"]): pk for pk, row in before.items()}
    kept = list(archive.kept_live(ANSWER))
    done = {int(record["pk"]) for record in kept} | found.withdrawals.get(ANSWER, set())
    people = list(stored._written(archive, stored.MEMBERSHIP))  # who joined since goes, with their answers
    live = stored.stored_rows(ANSWER, makerspace.pk, Q(
        updated_at__gt=since, source__in=BY_THE_MEMBER, membership_id__in=people))
    for pk, record in live.items():
        fields = record["fields"]
        there = asked.get((fields["membership"], fields["question_key"]))
        if pk in done or there in done:
            continue
        if there == pk:
            stored._keep(found, ANSWER, pk, {name: fields[name] for name in (
                "value", "question_type", "label", "source", "updated_at")})
            continue
        if there:  # given again under another number: the sealed text belongs to that row
            found.left_out[ANSWER] = found.left_out.get(ANSWER, set()) | {there}
        kept.append(record)
        found.withdrawals.setdefault(ANSWER, set()).add(pk)
    archive.keep_live(ANSWER, kept)


def _applications(makerspace, archive, found, since):
    """The applicant's present answers, and no document they took back: neither its row nor its file."""
    if not archive.carries(REQUEST):
        return
    live = stored.stored_rows(REQUEST, makerspace.pk, Q(pk__in=list(stored._written(archive, REQUEST))))
    files = stored._written(archive, FILE) if archive.carries(FILE) else {}
    now = stored.stored_rows(FILE, makerspace.pk, Q(state=ATTACHED))
    gone = {pk for pk, row in files.items() if row["state"] == ATTACHED and row["request"] in live and pk not in now}
    sent = _last_editor(makerspace, REQUEST, ("membership.answers_changed",), since) if since else {}
    edited = {pk for pk, actor in sent.items() if pk in live and log.same_person(actor, live[pk]["fields"]["user"])}
    changed = {files[pk]["request"] for pk in gone} | edited
    if gone:
        found.left_out[FILE] = found.left_out.get(FILE, set()) | gone
        found.released[FILE] = len(gone)
    for pk in changed:
        present = {name: live[pk]["fields"][name] for name in ("application_answers", "application_schema")}
        if pk in edited:
            stored._keep(found, REQUEST, pk, present)
        else:  # counted as a document already
            found.changes[REQUEST].setdefault(pk, {}).update(present)
    if not archive.carries(FILE):
        return
    # The present answers name the present documents: one sent since stays, one that was only uploaded is attached.
    mine = {pk: record for pk, record in now.items() if record["fields"]["request"] in changed}
    archive.keep_live(FILE, [record for pk, record in mine.items() if pk not in files])
    for pk, record in mine.items():
        if pk in files and files[pk]["state"] != ATTACHED:
            found.changes[FILE].setdefault(pk, {}).update(
                {name: record["fields"][name] for name in ("state", "request", "owner", "attached_at", "expires_at")})
