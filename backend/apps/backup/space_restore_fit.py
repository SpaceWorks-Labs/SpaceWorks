"""What the insert would refuse although nothing is missing: rows the schema cannot hold, and values that
another record holds now. The preview and apply both ask here, so a preview never says "fine" to a restore
that apply then refuses.
"""

from itertools import batched

from django.apps import apps

from .space_restore_plan import KEPT_LIVE, MAKERSPACE_KEEP_LIVE, SpaceRestoreError, live_queryset, prepared_record
from .space_restore_users import UserRemap

MAKERSPACE = "makerspaces.Makerspace"


def unfit_rows(makerspace, archive, ordered, planned, connection):
    """Blocking rows for values in use elsewhere; raises, as the insert would, for a row that does not fit."""
    if len(archive.rows(MAKERSPACE)) != 1:
        raise SpaceRestoreError("archive_unreadable", "The archive must carry exactly one makerspace row.")
    users = UserRemap(makerspace, archive, read_only=True)
    replaced = set(archive.replaced_labels())
    blocked = []
    for model in (apps.get_model(MAKERSPACE), *ordered):
        label = model._meta.label
        if label in KEPT_LIVE:  # inserted with ON CONFLICT DO NOTHING: the live record wins, nothing refuses
            continue
        skipped = planned.skipped.get(label, set())
        records = [users.remap(model, record) for record in archive.rows(label)
                   if model._meta.pk.to_python(record["pk"]) not in skipped]
        for record in records:
            prepared_record(model, record, connection)
        if not records or not (label == MAKERSPACE or label in replaced):
            continue
        # The space's own rows of this type go before the archive's come in, so their values are free.
        own = {makerspace.pk} if label == MAKERSPACE else set(
            live_queryset(label, makerspace.pk).values_list("pk", flat=True))
        for field in model._meta.concrete_fields:
            if not field.unique or label == MAKERSPACE and (field.primary_key or field.name in MAKERSPACE_KEEP_LIVE):
                continue
            wanted = {}
            for record in records:
                value = record["pk"] if field.primary_key else record["fields"].get(field.name)
                if value is not None:
                    wanted[field.to_python(value)] = record["pk"]
            for values in batched(wanted, 500):
                taken = model._base_manager.filter(**{f"{field.attname}__in": values}).exclude(pk__in=own)
                blocked.extend({"model": label, "pk": str(wanted[value]), "field": field.name,
                                "references": label, "reason": "value_taken"}
                               for value in taken.values_list(field.attname, flat=True))
    return blocked
