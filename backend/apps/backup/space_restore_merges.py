"""Merged people across a per-space restore (#128 C-17).

An archived row that names a person merged since the restore point follows
``merged_into`` to the survivor: a merge is never undone and a shell is never re-activated.
A relation the merge registry marks UNIQUE_RESOLVE (one row per person in its scope)
follows the merge engine's rule instead: the row moves to the survivor unless the archive
already gives the survivor that unique slot, in which case the survivor's own row wins and
the merged row comes back on the shell. A membership kept on a shell comes back REVOKED,
the only state a shell may hold one in. History the registry marks KEEP_ON_SHELL stays on
the shell, as it did in the merge, except where a database guard ties it to a row that
moves (``space_restore_ties``).
"""

from functools import lru_cache

from django.apps import apps
from django.db.models import UniqueConstraint

from apps.accounts.merge_registry_types import KEEP_ON_SHELL
from apps.accounts.models import User

from .space_restore_ties import PRESENTATION, TIED, TiedRows

MEMBERSHIP = "makerspaces.MakerspaceMembership"


@lru_cache(maxsize=None)
def unique_slots(model, field_name):
    """Every unique field set of ``model`` that contains the user field ``field_name``."""
    from apps.accounts.merge_registry import UNIQUE_RESOLVE, disposition_for

    if disposition_for(model._meta.label, field_name) != UNIQUE_RESOLVE:
        return ()
    sets = [tuple(constraint.fields) for constraint in model._meta.constraints
            if isinstance(constraint, UniqueConstraint) and field_name in constraint.fields]
    sets += [tuple(names) for names in model._meta.unique_together if field_name in names]
    if model._meta.get_field(field_name).unique:
        sets.append((field_name,))
    return tuple(sets)


class MergeFollow:
    def __init__(self, archive):
        self.archive = archive
        self.followed = 0
        self.kept_on_shell = 0
        self._survivors = {}
        self._direct = {}
        self._moved = set()
        self._tied = None
        self._membership_person = {}

    def survivor(self, user_id):
        """The live person ``user_id`` was merged into, transitively (itself if never merged)."""
        if user_id not in self._survivors:
            current, seen = user_id, set()
            while current not in seen:
                seen.add(current)
                following = (User._base_manager.filter(pk=current)
                             .values_list("merged_into_id", flat=True).first())
                if following is None:
                    break
                current = following
            self._survivors[user_id] = current
        return self._survivors[user_id]

    def resolve(self, model, field_name, fields, source, survivor, pk=None):
        """The user id this row's ``field_name`` takes; ``fields`` may be changed with it."""
        label = model._meta.label
        if (label, field_name) in TIED:
            target = self._ties().of(label, field_name, pk) or source
        elif survivor == source or _rule(label, field_name) == KEEP_ON_SHELL:
            target = source
        else:
            slots = _slots(label, field_name, fields, survivor)
            target = source if slots & (self._direct_slots(model, field_name) | self._moved) else survivor
            self._moved |= slots if target == survivor else set()
        if target != source:
            self.followed += 1
        elif survivor != source and _rule(label, field_name) != KEEP_ON_SHELL:
            self.kept_on_shell += 1
        if label == MEMBERSHIP and field_name == "user" and survivor != source:
            self._membership_person[str(pk)] = target
            if target == source:
                _revoke(fields, source)
        elif label == PRESENTATION:
            chosen = str(fields.get("selected_membership"))
            if self._membership_person.get(chosen, target) != target:
                _drop_selection(fields)
        return target

    def _ties(self):
        if self._tied is None:
            self._tied = TiedRows(self.archive, self.survivor, _slots, _rule)
        return self._tied

    def _direct_slots(self, model, field_name):
        """Slots the archive gives people who were never merged."""
        key = (model._meta.label, field_name)
        if key not in self._direct:
            slots = set()
            for row in self.archive.rows(key[0]) if self.archive is not None else ():
                value = row["fields"].get(field_name)
                if value not in (None, "") and self.survivor(int(value)) == int(value):
                    slots |= _slots(*key, row["fields"], int(value))
            self._direct[key] = slots
        return self._direct[key]


def _rule(label, field_name):
    from apps.accounts.merge_registry import disposition_for

    return disposition_for(label, field_name)


def _slots(label, field_name, fields, person):
    """The unique places a row holds when ``person`` is its ``field_name``."""
    return {(label, index, *(person if name == field_name else fields.get(name) for name in names))
            for index, names in enumerate(unique_slots(apps.get_model(label), field_name))
            if all(name == field_name or fields.get(name) is not None for name in names)}


def _revoke(fields, source):
    merged_at = User._base_manager.filter(pk=source).values_list("merged_at", flat=True).first()
    fields["status"] = "revoked"
    fields["revoked_at"] = fields.get("revoked_at") or (merged_at.isoformat() if merged_at else None)


def _drop_selection(fields):
    fields.update(selected_profile=None, selected_membership=None, print_photo_consent=False,
                  public_card_consent=False, public_card_scopes=[])
