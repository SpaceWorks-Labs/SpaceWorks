"""Somebody who left the space, or gave up their event place, by themselves after the backup stays out (decision 2366).

The proof is the audit log, which a restore never rolls back: the person was the actor. What staff ended follows the
backup, as before. An ended record comes back with its live end, together with what ended with it (cards, passes, an
offered transfer, the application behind a place). Money stays as it is: nothing is refunded, charged or cancelled here.
"""

from datetime import datetime
from typing import NamedTuple

from django.apps import apps
from django.db.models import Q
from django.utils.dateparse import parse_datetime

from . import space_restore_acts as log
from . import space_restore_withdrawals as stored
from .space_restore_refunds import ENDINGS

MEMBERSHIP, REGISTRATION, REQUEST = (
    "makerspaces.MakerspaceMembership", "events.EventRegistration", "makerspaces.MembershipRequest")
APPLICATION, COHORT = "events.HackathonApplication", "events.HackathonApplicationCohort"
TEAM, TEAM_MEMBER = "events.HackathonTeam", "events.HackathonTeamMember"
CREW, CREW_ACTIVE = "events.EventCrewMember", ("applied", "approved")
CARD, QR, PASS = "makerspaces.MemberCard", "boxes.QrCode", "makerspaces.GuestPass"
PLACE_WENT = ("released", "due_case")
PLACE = ("pending_approval", "registered", "waitlisted", "attended")
OVER = ("rejected", "declined", "expired", "withdrawn")
SUBJECTS = {MEMBERSHIP: ("makerspace_membership",), REGISTRATION: ("event_registration", "event_deposit"),
            REQUEST: ("membership_request",)}


class With(NamedTuple):
    """Rows of ``label`` that point at an ended record by ``link``: ended with it once ``at`` is set."""
    label: str
    link: str
    at: str
    copied: tuple


ENDED_WITH = {
    MEMBERSHIP: (
        With(CARD, "membership", "revoked_at", ("revoked_reason", "revoked_note", "printed_name")),
        With("card_designs.StaffCard", "membership", "revoked_at", ("revoked_reason",)),
        With("presence.PresenceSession", "membership", "ended_at", ("ended_by", "end_reason"))),
    REGISTRATION: (
        With("events.EventIdCard", "registration", "revoked_at", ("status", "revoked_by", "revoked_reason")),
        With("events.EventTicketTransfer", "registration", "decided_at", ("status", "accepted_by")),
        With("events.EventAttendanceReply", "registration", "replied_at", ("answer", "note", "effect"))),
}


def keep_departures(makerspace, archive, found):
    left = _left(makerspace, archive)
    _end(archive, found, MEMBERSHIP, left, makerspace)
    _end(archive, found, REQUEST, _their_applications(makerspace, archive, left), makerspace)
    crew = _left_the_crew(makerspace, archive, found)
    _end(archive, found, REGISTRATION, _given_up(makerspace, archive, crew), makerspace)
    for label, rows in ENDED_WITH.items():
        over = _ended(found, label)
        for row in rows if over else ():
            _with(makerspace, archive, found, row, over)
    _card_codes(makerspace, archive, found)
    _passes(makerspace, archive, found)
    _applications_behind(makerspace, archive, found)


def _open_before(archive, label):
    ending = ENDINGS[label]
    return {pk: row for pk, row in stored._written(archive, label).items()
            if row[ending.state] in ending.opened} if archive.carries(label) else {}


def _over_now(makerspace, archive, label, states):
    before = _open_before(archive, label)
    column = ENDINGS[label].state
    return stored.stored_rows(label, makerspace.pk, Q(**{"pk__in": list(before), f"{column}__in": states})) if before else {}


def _latest(makerspace, label, action, rows):
    """{pk: the last entry} of the rows it is about."""
    return {int(row["target_id"]): row for row in log.acts(makerspace.pk, label, (action,))
            if row["target_id"].isdigit() and int(row["target_id"]) in rows} if rows else {}


def _left(makerspace, archive):
    """Leaving the space and deleting the account write ``membership.left``; a merge or a removal does not."""
    over = _over_now(makerspace, archive, MEMBERSHIP, ("revoked",))
    acts = _latest(makerspace, MEMBERSHIP, "membership.left", over)
    return {pk: over[pk] for pk, act in acts.items()
            if all(log.same_person(actor, over[pk]["fields"]["user"])
                   for actor in (act["actor_id"], over[pk]["fields"]["revoked_by"]))}


def _their_applications(makerspace, archive, left):
    """What they had applied for ended when they left: open again, a paid one would admit them by itself."""
    people = {record["fields"]["user"] for record in left.values()}
    return {pk: record for pk, record in _over_now(makerspace, archive, REQUEST, ENDINGS[REQUEST].ended).items()
            if record["fields"]["user"] in people} if people else {}


def _left_the_crew(makerspace, archive, found):
    """{place: when} its holder left the crew by themselves. Their crew entry stays ended, unless they joined again."""
    acts = {int(act["target_id"]): act for act in log.acts(makerspace.pk, CREW, ("event.crew.withdrawn",))
            if act["target_id"].isdigit()}
    live = stored.stored_rows(CREW, makerspace.pk, Q(pk__in=list(acts), state="withdrawn")) if acts else {}
    own = {pk: row["fields"] for pk, row in live.items()
           if log.same_person(acts[pk]["actor_id"], row["fields"]["member"])}
    before = stored._written(archive, CREW) if own and archive.carries(CREW) else {}
    active = [pk for pk in own if pk in before and before[pk]["state"] in CREW_ACTIVE]
    back = {(row["fields"]["event"], row["fields"]["member"]) for row in stored.stored_rows(CREW, makerspace.pk, Q(
        member_id__in=[own[pk]["member"] for pk in active], state__in=CREW_ACTIVE)).values()} if active else set()
    for pk in active:
        if (own[pk]["event"], own[pk]["member"]) not in back:
            stored._keep(found, CREW, pk, {name: own[pk][name] for name in ("state", "version")})
    return {row["registration"]: acts[pk]["created_at"] for pk, row in own.items() if row["registration"]}


def _said_no(makerspace, over):
    """{place: when} the holder answered that they do not come, and the place went with that answer."""
    replies = _latest(makerspace, REGISTRATION, "event.attendance.replied", over)
    return {pk: act["created_at"] for pk, act in replies.items() if act["meta"].get("effect") in PLACE_WENT
            and log.same_person(act["actor_id"], over[pk]["fields"]["member"])}


def _given_up(makerspace, archive, crew):
    """Places the holder cancelled, and those of the team application that ended with it.

    An answer or leaving the crew frees the place in the name of the system, so their own entry is the proof.
    """
    over = _over_now(makerspace, archive, REGISTRATION, ("cancelled",))
    acts = {pk: act for pk, act in _latest(makerspace, REGISTRATION, "event.registration_cancelled", over).items()
            if not _older(act["created_at"], over[pk]["fields"]["cancelled_at"])}
    own = {pk for pk, act in acts.items() if log.same_person(act["actor_id"], over[pk]["fields"]["member"])}
    own |= {pk for entries in (crew, _said_no(makerspace, over)) for pk, moment in entries.items()
            if pk in over and not _older(moment, over[pk]["fields"]["cancelled_at"])}
    own |= _same_team_application(makerspace, acts, own)
    people = {over[pk]["fields"]["member"] for pk in own} - {None}
    # Somebody who came back has another place in the event. It is newer than the backup, so the old one returns.
    again = {(row["fields"]["event"], row["fields"]["member"]) for row in stored.stored_rows(
        REGISTRATION, makerspace.pk, Q(member_id__in=list(people), status__in=PLACE)).values()} if people else set()
    return {pk: over[pk] for pk in own if (over[pk]["fields"]["event"], over[pk]["fields"]["member"]) not in again}


def _older(moment, than):
    """An entry from before the present cancellation proves nothing about it."""
    than = than if isinstance(than, datetime) or not than else parse_datetime(str(than))
    return bool(than) and moment < than


def _same_team_application(makerspace, acts, own):
    if not own:
        return set()
    rows = stored.stored_rows(APPLICATION, makerspace.pk, Q(registration_id__in=list(acts))).values()
    cohorts = {row["fields"]["registration"]: row["fields"]["cohort"] for row in rows}
    ended = {(cohorts[pk], acts[pk]["actor_id"]) for pk in own if pk in acts and cohorts.get(pk)}
    return {pk for pk, cohort in cohorts.items() if (cohort, acts[pk]["actor_id"]) in ended}


def _end(archive, found, label, records, makerspace):
    ending = ENDINGS[label]
    for pk, record in records.items():
        live = record["fields"]
        if ending.state not in found.changes[label].get(pk, {}):  # otherwise a refund or an erasure ended it already
            stored._keep(found, label, pk, {name: live[name] for name in (ending.state, *ending.copied)})
    # The charge ended with it, or was paid and stays paid: the payment has not lost what it was for.
    if records:
        found.explained |= _payments(makerspace, SUBJECTS[label], records)


def _payments(makerspace, kinds, pks):
    return set(apps.get_model("payments.Payment")._base_manager.filter(
        makerspace_id=makerspace.pk, subject_type__in=kinds, subject_id__in=list(pks)).values_list("pk", flat=True))


def _ended(found, label):
    ending = ENDINGS[label]
    return {pk for pk, change in found.changes.get(label, {}).items() if change.get(ending.state) in ending.ended}


def _copy(found, label, pk, record, names):
    found.changes[label].setdefault(pk, {}).update({name: record["fields"][name] for name in names})


def _with(makerspace, archive, found, row, over):
    before = {pk for pk, fields in stored._written(archive, row.label).items()
              if fields.get(row.link) in over and not fields.get(row.at)} if archive.carries(row.label) else ()
    if before:
        for pk, record in stored.stored_rows(row.label, makerspace.pk, Q(pk__in=list(before))).items():
            if record["fields"][row.at]:
                _copy(found, row.label, pk, record, (row.at, *row.copied))


def _card_codes(makerspace, archive, found):
    """A revoked member card has no QR code that still works."""
    cards = {pk for pk, change in found.changes.get(CARD, {}).items() if change.get("revoked_at")}
    if cards and archive.carries(QR):
        before = stored._written(archive, QR)
        codes = stored.stored_rows(QR, makerspace.pk, Q(
            target_type="member_card", target_id__in=list(cards), status="revoked"))
        for pk, record in codes.items():
            if pk in before and before[pk]["status"] == "active":
                _copy(found, QR, pk, record, ("status", "revoked_at"))


def _passes(makerspace, archive, found):
    """The day pass that came with a place ends with it."""
    from apps.events.guest_pass_adapter import operation_id

    over = _ended(found, REGISTRATION)
    if not over or not archive.carries(PASS):
        return
    places = stored._written(archive, REGISTRATION)
    bases = {operation_id(places[pk]["event"], pk) for pk in over if pk in places}
    before = {pk: row for pk, row in stored._written(archive, PASS).items() if row["status"] in ENDINGS[PASS].opened
              and (row["operation_id"] or "").partition("-g")[0] in bases}
    live = stored.stored_rows(PASS, makerspace.pk, Q(pk__in=list(before), status="revoked")) if before else {}
    for pk, record in live.items():
        _copy(found, PASS, pk, record, ("status", *ENDINGS[PASS].copied))


def _applications_behind(makerspace, archive, found):
    """A hackathon application and its place always say the same; a team that loses somebody is marked for staff."""
    over = _ended(found, REGISTRATION)
    if not over or not archive.carries(APPLICATION):
        return
    before = stored._written(archive, APPLICATION)
    ended = {pk for pk, row in before.items() if row["registration"] in over and row["state"] not in OVER}
    live = stored.stored_rows(APPLICATION, makerspace.pk, Q(pk__in=list(ended), state__in=OVER)) if ended else {}
    for pk, record in live.items():
        _copy(found, APPLICATION, pk, record, ("state", "version", "response_at", "rsvp_accepted_at"))
    cohorts = {before[pk]["cohort"] for pk in live} - {None}
    whole = {cohort for cohort in cohorts if all(
        pk in live or row["state"] in OVER for pk, row in before.items() if row["cohort"] == cohort)}
    if whole and archive.carries(COHORT):
        for pk, record in stored.stored_rows(COHORT, makerspace.pk, Q(pk__in=list(whole), state__in=OVER)).items():
            _copy(found, COHORT, pk, record, ("state", "version"))
    if live and archive.carries(TEAM_MEMBER):
        for row in stored._written(archive, TEAM_MEMBER).values():
            if row["application"] in live and row["state"] == "active":
                found.changes[TEAM].setdefault(row["team"], {})["eligibility_issue"] = True
