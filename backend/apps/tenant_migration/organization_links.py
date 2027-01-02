"""An organization never travels with one space, and a link to it never stops the import (decision 2374).

Where the link may be empty it is cleared and named in the import report. Where the row makes no sense
without the organization it is left out, together with every row that points at it, and counted by kind.
Money that was paid or owed always travels as a record, without the link.
"""
from django.apps import apps

from .archive_stream import PORTABLE_DATASETS

#: Cleared: the row stands on its own, and the column named here keeps a text for a person to read.
CLEARED = {"payments.Sponsor": "name", "events.EventSponsor": "label", "events.EventVenueFee": None}
#: Left out when the organization column is filled: an organization's handle, card rules and ID programmes.
LEFT_OUT = ("id_programmes.IdProgramme", "card_designs.CardDesign", "card_designs.CardApprovalSetting",
            "makerspaces.PublicHandle")


def _rows(archive, label):
    return archive.rows(label) if label in PORTABLE_DATASETS else ()


def _pk(label):
    return apps.get_model(label)._meta.pk.attname


def _links_to(labels):
    """``(label, column, target label)`` for every travelling link to one of these kinds."""
    for label in PORTABLE_DATASETS:
        for field in apps.get_model(label)._meta.local_concrete_fields:
            if field.is_relation and field.related_model and field.related_model._meta.label in labels:
                yield label, field.attname, field.related_model._meta.label


def left_out(archive):
    """``{label: archived ids}`` of every row that gets no row on this server."""
    gone = {}
    for label in LEFT_OUT:
        ids = {str(row[_pk(label)]) for row in _rows(archive, label) if row.get("organization_id")}
        if ids:
            gone[label] = ids
    return with_rows_pointing_at(archive, gone)


def with_rows_pointing_at(archive, gone):
    """The same ids, and those of every travelling row that links to one of them."""
    grew = bool(gone)
    while grew:
        grew = False
        for label, column, target in list(_links_to(gone)):
            found = {str(row[_pk(label)]) for row in _rows(archive, label)
                     if row.get(column) is not None and str(row[column]) in gone[target]}
            if found - gone.get(label, set()):
                gone.setdefault(label, set()).update(found)
                grew = True
    return gone


def clear(model, values):
    """Empty the organization column of a row that travels without it."""
    if model._meta.label in CLEARED:
        values[model._meta.get_field("organization").column] = None


def report(archive, gone):
    cleared = []
    for label, text in CLEARED.items():
        for row in _rows(archive, label):
            if row.get("organization_id") and str(row[_pk(label)]) not in gone.get(label, ()):
                cleared.append({"record": label, "id": str(row[_pk(label)]),
                                "name": str(row.get(text) or "") if text else ""})
    return {"cleared": cleared,
            "left_out": [{"record": label, "count": len(ids)} for label, ids in sorted(gone.items())]}


def linked_count(makerspace_id):
    """How many rows of the space hold a link to an organization; a move cannot take that link."""
    return sum(apps.get_model(label)._base_manager.filter(
        makerspace_id=makerspace_id, organization__isnull=False).count()
        for label in (*CLEARED, *LEFT_OUT) if apps.is_installed(f"apps.{label.split('.')[0]}"))


def export_notice(makerspace_id):
    """One line for the operator of the old server, or nothing when no row of the space has such a link."""
    total = linked_count(makerspace_id)
    if not total:
        return ""
    return (f"{total} record{'s' if total > 1 else ''} of this space point{'' if total > 1 else 's'} to an "
            "organization. Organizations do not move with a space: those records arrive without the link, "
            "or are left out, and the import report names them.")
