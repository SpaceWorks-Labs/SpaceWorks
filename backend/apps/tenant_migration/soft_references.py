"""Plain numbers that name a record, when that record was deleted at the source (B08-r2 F2).

A foreign key cannot outlive its target. A number in an ordinary column, or inside JSON, can: a QR label
of a purged member card, a prize that was removed after a snapshot was sealed. The row is history and
travels, so its number becomes one that no record has or will ever have. That is what the source holds
too, and it is the rule for payments of purged subjects (decision 2214). Without it the import would
stop, or the number would point at an unrelated record of the new server.

The same holds for a record the import left out on purpose (`row_dispositions.leave_out`). Any other record that IS
in the archive and has no mapping is a fault of the import itself, and still stops it.
"""
from contextlib import contextmanager

from django.apps import apps

from .insertion_errors import PrimaryKeyMapUnavailable
from .target_projection import FK_POLICIES, ROW_POLICIES, ReferenceDisposition, RowDisposition

# Nullable columns that hold one record's number and need nothing else done to the row.
PLAIN_REFERENCES = {
    "card_designs.CardTemplate": ("source_design_id", "card_designs.CardDesign"),
    "makerspaces.VolunteerHourEntry": ("source_ref", "events.EventContributionHours"),
    # A profile project belongs to the person's account and is never in the archive: the hide matches nothing.
    "makerspaces.ShowcaseHide": ("project_id", "makerspaces.AccountProject"),
    # Money outlives its event, and staff rights are read from this number.
    "payments.EventFinanceBudget": ("event_id_snapshot", "events.Event"),
    "payments.EventPayoutObligation": ("event_id_snapshot", "events.Event"),
    "payments.FinanceAttachment": ("event_id_snapshot", "events.Event"),
}


# Documents that name a person inside sealed text, which is opened only when the row is rewritten, after the
# people are resolved. Somebody no foreign key collected is left unnamed there (an unused number): never
# another person, and not a reason to stop the move.
SEALED_PEOPLE = frozenset({("payments.EventPayoutObligationRevision", "accounts.User")})


def remap_plain(label, row, map_id):
    field, target = PLAIN_REFERENCES.get(label, (None, None))
    if field and row[field] is not None:
        row[field] = map_id(target, row[field])


@contextmanager
def named(model_label, field):
    """A refusal for a number inside a document says which model and field hold it (never the value)."""
    try:
        yield
    except PrimaryKeyMapUnavailable as exc:
        raise PrimaryKeyMapUnavailable(f"{exc} It is named by {model_label}.{field}.") from exc


def map_reference(source_label, target_label, value, pk_map, references):
    model = apps.get_model(target_label)
    try:
        return pk_map.lookup(model, value)
    except PrimaryKeyMapUnavailable:
        if (source_label, target_label) not in SEALED_PEOPLE and not is_absent(target_label, value, references):
            raise
    references.absent_references.add((source_label, target_label, str(value)))
    return inert_id(target_label, value, pk_map, references)


def mapper(source_label, pk_map, references):
    """``map_id(target_label, value)`` for the readers of typed JSON documents."""
    return lambda target, value: map_reference(source_label, target, value, pk_map, references)


def optional_reference(source_label, target_label, value, pk_map, references):
    """The same for a link, which is left out rather than kept dead: None when the record is gone."""
    try:
        return pk_map.lookup(apps.get_model(target_label), value)
    except PrimaryKeyMapUnavailable:
        if not is_absent(target_label, value, references):
            raise
    references.absent_references.add((source_label, target_label, str(value)))
    return None


def is_absent(target_label, value, references):
    archived = getattr(references, "archived", None)  # a caller without an archive cannot tell: stay strict
    return archived is not None and not archived(target_label, value)


def stays_behind(target_label, value, references):
    """A record that exists on the old server and gets no row here, on purpose.

    Either the import left it out, or it is of a kind that only partly travels (an open application, an upload
    that was never finished) and the export left it out already. Any other missing record is a fault.
    """
    if str(value) in getattr(references, "left_out", {}).get(target_label, ()):
        return True
    policy = ROW_POLICIES.get(target_label)
    return bool(policy and policy.disposition is RowDisposition.DROP and is_absent(target_label, value, references))


def needs_one_that_stays_behind(model, row, references):
    """Whether a row cannot stand here, because a link it must have names such a record. The report counts it.

    A membership is not asked about: whoever is moved without one is checked before the import starts, and a row
    that still needs it must stop the move (`identity_decision_validation`).
    """
    for field in model._meta.local_concrete_fields:
        if not field.is_relation or field.null or not row.get(field.attname):
            continue
        target = field.related_model._meta.label
        policy = FK_POLICIES.get((model._meta.label, field.name))
        if target == "makerspaces.MakerspaceMembership" or (
                policy and policy.disposition is not ReferenceDisposition.REMAP_RESOLVED):
            continue
        if stays_behind(target, row[field.attname], references):
            references.absent_references.add((model._meta.label, target, str(row[field.attname])))
            return True
    return False


def inert_id(target_label, value, pk_map, references):
    """One missing record keeps one number wherever it is named."""
    key = (target_label, str(value))
    if key not in references.inert_ids:
        references.inert_ids[key] = pk_map.reserve_inert(apps.get_model(target_label))
    return references.inert_ids[key]


def report(references):
    """What the import report says: which records name how many deleted ones."""
    counts = {}
    for source_label, target_label, _value in references.absent_references:
        counts[(source_label, target_label)] = counts.get((source_label, target_label), 0) + 1
    return [{"record": source, "deleted_record": target, "count": count}
            for (source, target), count in sorted(counts.items())]
