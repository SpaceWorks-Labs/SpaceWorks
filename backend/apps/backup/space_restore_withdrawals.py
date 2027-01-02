"""Keep what people withdrew, switched off or erased after the backup (decision 2348).

Runs with the other stale rows, before anything is deleted. Values are compared and copied as they are stored, in the
form the archive has, so nothing is decrypted; the report counts them and never names a person or a value.
"""

from django.apps import apps
from django.db.models import Q

from apps.encryption.crypto import PiiError

from .raw_projection import fixture_payload, raw_records
from .space_restore_choices import (ERASURE, GALLERY, GALLERY_ITEM, HISTORIES, LIVE_DECIDES, RESUME, RESUME_WORK, RETIRED)
from .space_restore_plan import live_queryset
from .space_restore_refunds import ENDINGS

ANSWER = "member_answers.MemberAnswer"
MEMBERSHIP, CARD = "makerspaces.MakerspaceMembership", "makerspaces.MemberCard"
EMPTY = (None, "", [], {}, "[]", "{}", "null")


def keep_withdrawals(makerspace, archive, found):
    """Add to ``found`` the live values that stay; the archive takes over the live rows that stay."""
    for label, rule in LIVE_DECIDES.items():
        if not archive.carries(label):
            continue  # the live rows are not replaced
        archived = _written(archive, label)
        if not archived and not rule.since:
            continue
        live = stored_rows(label, makerspace.pk, Q() if rule.since else Q(pk__in=list(archived)))
        if rule.person:
            archived = {pk: fields for pk, fields in archived.items() if fields[rule.person]}
            live = {pk: record for pk, record in live.items() if record["fields"][rule.person]}
        _changes(label, rule, archived, live, found)
        if rule.since:
            _rows_since(archive, label, rule, archived, live, found)
        if rule.released and (gone := archived.keys() - _same_choice(rule, archived, live).keys()):
            found.left_out[label] = found.left_out.get(label, set()) | gone
            found.released[label] = len(gone)
    _withdrawn_answers(makerspace, archive, found)
    _deleted_resumes(makerspace, archive, found)
    _gallery_versions(makerspace, archive, found)
    _histories(makerspace, archive, found)
    _erased_memberships(makerspace, archive, found)


def _written(archive, label):
    """{pk: fields} as the backup holds them, without the live rows an earlier look at this archive added."""
    return {int(row["pk"]): row["fields"] for row in archive.written_rows(label)}


def stored_rows(label, makerspace_id, only):
    """{pk: archive record} of the live rows, with sealed values still sealed."""
    model = apps.get_model(label)
    records = fixture_payload(model, raw_records(live_queryset(label, makerspace_id).filter(only).order_by("pk"), model))
    return {int(record["pk"]): record for record in records}


def stricter(rule, live, archived):
    """The columns of one archived row that the live row decides, with their live values."""
    old, change = {**dict.fromkeys(live), **archived}, {}  # an older backup may not have every column

    def copy(names):
        change.update({name: live[name] for name in names})

    for name in rule.off:
        if old[name] and not live[name]:
            change[name] = False
    for name in rule.hide:
        if live[name] and not old[name]:
            change[name] = True
    for group in rule.gone:
        if live[group[0]] in EMPTY and old[group[0]] not in EMPTY:
            copy(group)
    for group in rule.ended:
        if live[group[0]] and not old[group[0]]:
            copy(group)
    for group in rule.replaced:
        if old[group[0]] and live[group[0]] != old[group[0]]:
            copy(group)
    for name in rule.narrowed:
        still = [item for item in old[name] or [] if item in (live[name] or [])]
        if still != (old[name] or []):
            change[name] = still
    for name in rule.refused:
        still = {purpose: _refused(answer, (live[name] or {}).get(purpose))
                 for purpose, answer in (old[name] or {}).items()}
        still = {purpose: answer for purpose, answer in still.items() if answer is not None}
        if still != (old[name] or {}):
            change[name] = still
    for column, states, *rest in rule.states:
        if live[column] in states and old[column] not in states:
            copy((column, *rest))
    for column, states, *flags in rule.closes:
        if live[column] in states and old[column] not in states:
            change.update({name: False for name in flags if old[name]})
    for name in rule.whole:
        if live[name] != old[name]:
            copy((name,))
    if change:
        copy(rule.also)
    # Naming a value that is the same anyway would make the change look larger than it is.
    return {name: value for name, value in change.items() if archived.get(name) != value or name not in archived}


def _refused(answer, now):
    if not (isinstance(answer, dict) and answer.get("accepted")):
        return answer
    return answer if isinstance(now, dict) and now.get("accepted") else now


def _keyed(rule, fields):
    return tuple(str(fields.get(name)) for name in rule.key)


def _same_choice(rule, archived, live):
    """archived pk -> live pk: by id, or by what the choice is about when it was made again under another id."""
    pairs = {pk: pk for pk in archived if pk in live}
    if rule.key:
        others = {_keyed(rule, live[pk]["fields"]): pk for pk in live if pk not in pairs}
        for pk in archived:
            if pk not in pairs and (other := others.get(_keyed(rule, archived[pk]))):
                pairs[pk] = other
    return pairs


def _changes(label, rule, archived, live, found):
    for pk, live_pk in _same_choice(rule, archived, live).items():
        change = stricter(rule, live[live_pk]["fields"], archived[pk])
        if change:
            _keep(found, label, pk, change)


def _keep(found, label, pk, change):
    row = found.changes[label].setdefault(pk, {})
    row.update(change)
    found.withdrawals.setdefault(label, set()).add(pk)


def _rows_since(archive, label, rule, archived, live, found):
    taken = set(_same_choice(rule, archived, live).values())
    column, values = rule.since if len(rule.since) == 2 else (None, ())
    kept = [record for pk, record in live.items() if pk not in taken and pk not in archived
            and (column is None or record["fields"][column] in values)]
    if kept:
        archive.keep_live(label, kept)
        found.withdrawals.setdefault(label, set()).update(int(record["pk"]) for record in kept)


def _withdrawn_answers(makerspace, archive, found):
    """A withdrawn answer is a row that holds "null", sealed: it also hides what the application said (``store``)."""
    if not archive.carries(ANSWER):
        return
    archived = _written(archive, ANSWER)
    by_question = {(int(row["membership"]), row["question_key"]): pk for pk, row in archived.items()}
    live = stored_rows(ANSWER, makerspace.pk, Q())
    asked = [pk for pk, record in live.items() if pk not in archived or archived[pk]["value"] != record["fields"]["value"]]
    kept = []
    for pk in sorted(row.pk for row in live_queryset(ANSWER, makerspace.pk).filter(pk__in=asked) if _is_withdrawn(row)):
        fields = live[pk]["fields"]
        there = by_question.get((int(fields["membership"]), fields["question_key"]))
        if there == pk:
            _keep(found, ANSWER, pk, {"value": fields["value"]})
        elif there:  # asked again under another id: a sealed value belongs to its own row
            _keep(found, ANSWER, there, {"value": ""})
        else:
            kept.append(live[pk])
    if kept:
        archive.keep_live(ANSWER, kept)
        found.withdrawals.setdefault(ANSWER, set()).update(int(record["pk"]) for record in kept)


def _is_withdrawn(answer):
    try:
        return answer.value in ("", "null")
    except PiiError:
        return False  # nobody can read it, so it cannot be told from any other answer


def _deleted_resumes(makerspace, archive, found):
    """A résumé the person deleted, or whose time ended, stays deleted; its clean-up goes on where it was."""
    if not archive.carries(RESUME):
        return
    archived = _written(archive, RESUME)
    gone = {pk for pk, record in stored_rows(RESUME, makerspace.pk, Q(state__in=RETIRED)).items()
            if pk in archived and archived[pk]["state"] not in RETIRED and _whole(found, RESUME, pk, record)}
    if not gone or not archive.carries(RESUME_WORK):
        return
    works = _written(archive, RESUME_WORK)
    for pk, record in stored_rows(RESUME_WORK, makerspace.pk, Q(participant_asset_id__in=gone)).items():
        if pk in works:
            found.changes[RESUME_WORK].setdefault(pk, {}).update(record["fields"])


def _whole(found, label, pk, record):
    _keep(found, label, pk, {name: value for name, value in record["fields"].items() if name not in ("event", "member")})
    return True


def _gallery_versions(makerspace, archive, found):
    """A single file taken out of the gallery is a new version of the team's consent."""
    items = found.changes.get(GALLERY_ITEM)
    if not items or not archive.carries(GALLERY):
        return
    consents = {int(row["consent"]) for pk, row in _written(archive, GALLERY_ITEM).items() if pk in items}
    for pk, record in stored_rows(GALLERY, makerspace.pk, Q(pk__in=consents)).items():
        found.changes[GALLERY].setdefault(pk, {})["version"] = record["fields"]["version"]


def _histories(makerspace, archive, found):
    for label, consent, entry in HISTORIES:
        changed = found.changes.get(consent)
        if not changed or not archive.carries(label):
            continue
        written = {tuple(row[name] for name in entry) for row in _written(archive, label).values()}
        archive.keep_live(label, [
            record for record in stored_rows(label, makerspace.pk, Q(consent_id__in=list(changed))).values()
            if tuple(record["fields"][name] for name in entry) not in written])


def _erased_memberships(makerspace, archive, found):
    """The space erased these memberships since. They come back ended, and ``erase_again`` empties them once more."""
    if not archive.carries(ERASURE):
        return
    before = {pk for pk, row in _written(archive, ERASURE).items() if row["status"] == "approved"}
    approved = stored_rows(ERASURE, makerspace.pk, Q(status="approved"))
    since = [record["fields"] for pk, record in approved.items() if pk not in before]
    found.erased_guests |= {int(row["holder"]) for row in since if row["holder"]}  # a pass, never a membership (2363)
    if not archive.carries(MEMBERSHIP):
        return
    erased = {int(row["membership"]) for row in since if row["membership"]}
    members = _written(archive, MEMBERSHIP)
    erased &= set(members)
    if not erased:
        return
    found.erased_memberships |= erased
    found.withdrawals.setdefault(MEMBERSHIP, set()).update(erased)
    ending = ENDINGS[MEMBERSHIP]
    for pk, record in stored_rows(MEMBERSHIP, makerspace.pk, Q(pk__in=erased)).items():
        live = record["fields"]
        if live["status"] in ending.ended and members[pk]["status"] not in ending.ended:
            found.changes[MEMBERSHIP].setdefault(pk, {}).update(
                {name: live[name] for name in ("status", *ending.copied)})
    if archive.carries(CARD):
        cards = _written(archive, CARD)
        for pk, record in stored_rows(CARD, makerspace.pk, Q(membership_id__in=erased, revoked_at__isnull=False)).items():
            if pk in cards:
                found.changes[CARD].setdefault(pk, {}).update({name: record["fields"][name] for name in (
                    "printed_name", "revoked_at", "revoked_reason", "revoked_note")})


def erase_again(makerspace, membership_ids, guest_ids=()):
    """Blank what the restore brought back about people this space erased since; the same code as the erasure."""
    from apps.makerspaces.guest_erasure import scrub_guests
    from apps.makerspaces.membership_erasure import anonymise
    from apps.makerspaces.models import MakerspaceMembership

    rows = MakerspaceMembership._base_manager.filter(makerspace_id=makerspace.pk, pk__in=membership_ids)
    for membership in rows.select_related("user", "makerspace").order_by("pk"):
        anonymise(membership)
    scrub_guests(makerspace.pk, guest_ids)


def report(withdrawals, released):
    """Counts per type only: who withdrew what is nobody's business in a restore report."""
    counts = {label: len(withdrawals.get(label, ())) + released.get(label, 0) for label in {*withdrawals, *released}}
    return [{"label": label, "name": str(apps.get_model(label)._meta.verbose_name_plural), "count": count}
            for label, count in sorted(counts.items()) if count]
