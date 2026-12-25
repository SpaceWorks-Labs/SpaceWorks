"""Archived rows a restore must not bring back, and everything that hangs off them.

A membership whose account has since been retired (or is a platform account) cannot
exist again: the account guards refuse it, and a retired account is never resurrected.
Such a row is skipped, and so is every archived row that depends on a skipped row,
following the foreign key's ``on_delete`` exactly as a delete would: CASCADE skips the
dependent, SET_NULL clears the reference, anything else refuses the restore.

An archived row may also point at a row the restore does not bring back: one outside the
space's own data (a member's own project, a sent email, an organization) that was deleted
since the backup. Deleting it live cleared or removed the row that pointed at it, so the
same ``on_delete`` applies here. ``MISSING_TARGET`` decides the keys whose rule is PROTECT
or RESTRICT; a test refuses an undecided one.
"""

from collections import defaultdict
from functools import lru_cache

from django.apps import apps
from django.db import models
from django.utils.translation import gettext

from .space_restore_merges import drop_selection
from .space_restore_plan import KEPT_LIVE, SpaceRestoreError, live_queryset
from .space_restore_stale import StaleRows, stale_rows
from .space_restore_ties import PRESENTATION

CLEAR, SKIP, REFUSE = "clear", "skip", "refuse"
MISSING_TARGET = {
    # The preview is the proof for sending; it went with the message, so the message is withdrawn.
    ("events.EventBroadcast", "confirmed_preview"): CLEAR,
    # Live, the consent and its endpoint are only ever erased together.
    ("integrations.MessagingConsent", "endpoint"): SKIP,
    # A search key generation is never deleted, and a programme cannot exist without its organization.
    ("events.EventRegistration", "email_hash_generation"): REFUSE,
    ("id_programmes.IdProgramme", "organization"): REFUSE,
}


@lru_cache(maxsize=None)
def _relations(model):
    return tuple(field for field in model._meta.concrete_fields if field.is_relation and field.related_model)


def _by_on_delete(field):
    on_delete = field.remote_field.on_delete
    if on_delete is models.CASCADE:
        return SKIP
    return CLEAR if on_delete is models.SET_NULL and field.null else REFUSE


def rule_for_missing(label, field):
    return MISSING_TARGET.get((label, field.name)) or _by_on_delete(field)


def returning_rows(model, archive):
    """The archive's rows a restore inserts: of a kept type only those the live table lost."""
    label = model._meta.label
    rows = archive.rows(label)
    if label not in KEPT_LIVE or not rows:
        return rows
    live = set(model._base_manager.filter(pk__in=[row["pk"] for row in rows]).values_list("pk", flat=True))
    return [row for row in rows if model._meta.pk.to_python(row["pk"]) not in live]


def missing_targets(makerspace_id, archive, ordered):
    """{label: pks} the returning rows point at although nothing will be there after the restore."""
    restored = {model._meta.label for model in ordered}
    wanted = defaultdict(set)
    for model in ordered:
        # Accounts follow ``UserRemap``; links to spaces are the slice's own boundary (#113).
        fields = [field for field in _relations(model)
                  if field.related_model._meta.label not in ("accounts.User", "makerspaces.Makerspace")]
        for row in returning_rows(model, archive) if fields else ():
            for field in fields:
                value = row["fields"].get(field.name)
                if value not in (None, ""):
                    wanted[field.related_model._meta.label].add(field.related_model._meta.pk.to_python(value))
    missing = {}
    for label, pks in wanted.items():
        if label in restored:
            pks = pks - archive.pks(label)
        if pks:
            pks = pks - _staying(makerspace_id, label, pks, replaced=label in restored and label not in KEPT_LIVE)
        if pks:
            missing[label] = pks
    return missing


def _staying(makerspace_id, label, pks, *, replaced):
    found = set(apps.get_model(label)._base_manager.filter(pk__in=pks).values_list("pk", flat=True))
    if found and replaced:  # this space's own live rows of a replaced type go
        found -= set(live_queryset(label, makerspace_id).filter(pk__in=found).values_list("pk", flat=True))
    return found


class ArchiveSkips:
    """``refused`` given (the read-only walk): collects what an insert would raise."""

    def __init__(self, missing=None, refused=None, stale=None):
        self.missing = missing or {}
        self.stale = stale or StaleRows()
        self.refused = refused
        self.skipped = defaultdict(set)
        self.cleared = defaultdict(int)
        self._unavailable_users = None

    def admit(self, model, record):
        """The record to insert (possibly with references cleared), or None to skip it."""
        label = model._meta.label
        if label == "makerspaces.MakerspaceMembership" and int(record["fields"]["user"]) in self._users():
            return self._skip(label, model, record)
        if model._meta.pk.to_python(record["pk"]) in self.stale.left_out.get(label, ()):
            return self._skip(label, model, record)
        change = self.stale.changes.get(label, {}).get(model._meta.pk.to_python(record["pk"]))
        if change:
            record = {**record, "fields": {**record["fields"], **change}}
        fields = None
        for field in _relations(model):
            rule = self._rule(label, field, record["fields"].get(field.name))
            if rule is None:
                continue
            if rule == SKIP:
                return self._skip(label, model, record)
            if rule == REFUSE:
                self._refuse(label, field, record)
                continue
            fields = fields or dict(record["fields"])
            fields[field.name] = None
            self.cleared[f"{label}.{field.name}"] += 1
            if (label, field.name) == ("events.EventBroadcast", "confirmed_preview") and fields["status"] == "scheduled":
                fields.update(status="cancelled", available_at=None)
        if label == PRESENTATION:
            chosen = fields or record["fields"]
            if not (chosen.get("selected_profile") and chosen.get("selected_membership")):
                fields = dict(chosen)  # no photo is chosen any more, so no consent to show one may stay
                drop_selection(fields)
        return record if fields is None else {**record, "fields": fields}

    def counts(self):
        return {label: len(pks) for label, pks in self.skipped.items()}

    def _rule(self, label, field, value):
        """What a reference to a row that will not be there asks for; None when it will."""
        target = field.related_model._meta.label
        skipped, missing = self.skipped.get(target), self.missing.get(target)
        if value in (None, "") or not (skipped or missing):
            return None
        pk = field.related_model._meta.pk.to_python(value)
        if missing and pk in missing:
            return rule_for_missing(label, field)
        return _by_on_delete(field) if skipped and pk in skipped else None

    def _refuse(self, label, field, record):
        if self.refused is None:
            raise SpaceRestoreError("archive_conflict", gettext(
                "%(label)s row %(pk)s depends on a row that cannot come back.") % {"label": label, "pk": record["pk"]})
        self.refused.append({"model": label, "pk": str(record["pk"]), "field": field.name,
                             "references": field.related_model._meta.label, "reason": "target_deleted"})

    def _skip(self, label, model, record):
        pk = model._meta.pk.to_python(record["pk"])
        self.skipped[label].add(pk)
        self.stale.withdrawals.get(label, set()).discard(pk)  # it is not there, so nothing about it was kept
        return None

    def _users(self):
        if self._unavailable_users is None:
            from django.db.models import Q

            from apps.accounts.models import User
            from apps.accounts.staff_identity import platform_q
            self._unavailable_users = set(User.objects.filter(
                Q(retired_at__isnull=False) | platform_q()).values_list("pk", flat=True))
        return self._unavailable_users


def planned_skips(makerspace, archive, ordered):
    """Walk the returning rows as the insert will, without writing: what is cleared, left out or refused."""
    from .space_restore_users import UserRemap

    stale = stale_rows(makerspace, archive)  # first: it may add live rows that stay to the archive's
    users = UserRemap(makerspace, archive, read_only=True)
    skips = ArchiveSkips(missing_targets(makerspace.pk, archive, ordered), refused=[], stale=stale)
    for model in ordered:
        for record in returning_rows(model, archive):
            skips.admit(model, users.remap(model, record))
    return skips
