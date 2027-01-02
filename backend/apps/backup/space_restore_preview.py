"""Read-only preview of a per-space restore and the live fingerprint apply re-checks.

The preview never writes: it compares the archive with the live space, walks the
references a restore would have to resolve (``space_restore_graph`` in read-only mode)
and lists what is kept and flagged. ``blocked`` is true while any row outside the space
would dangle (#113); the restore cannot be confirmed until that is resolved.
"""

import hashlib

from django.apps import apps
from django.conf import settings
from django.db import connection
from itertools import batched
from django.utils.dateparse import parse_datetime
from django.utils.text import capfirst

from .space_restore_checks import mismatched_loan_links, stations_to_set_up
from .space_restore_damage import damaged_files
from .space_restore_fit import unfit_rows
from .space_restore_graph import inbound_edges, resolve, foreign_pks
from .space_restore_keys import required_versions
from .space_restore_merges import MergeFollow
from .space_restore_money import MONEY_PARENTS, MONEY_RECORDS
from .space_restore_org_cards import shared_designs_kept
from .space_restore_payment_notice import preview_change
from .space_restore_plan import KEPT_LIVE, MONEY_LABELS, live_queryset, restorable_labels
from .space_restore_skips import planned_skips
from .space_restore_stock import shop_counts_to_check, shop_sales_reapplied, variants_unlinked
from .space_restore_subjects import payments_without_subject
from .space_restore_users import user_fk_names

MONEY_LISTED = 200


def also_deleted(outcome):
    """Records outside the replaced types that go with what the restore removes, by type."""
    return [{"label": label, "name": type_name(label), "count": len(pks)}
            for label, pks in sorted(outcome.deleted.items())]


def type_name(label):
    """A record type in words a person reads, instead of its code."""
    return capfirst(str(apps.get_model(label)._meta.verbose_name_plural))


def live_fingerprint(makerspace):
    """Digest of the live rows a restore replaces or keeps; drift refuses the apply."""
    digest = hashlib.sha256(str(makerspace.pk).encode())
    if settings.SPACE_RESTORE_VERIFY_ROW_CONTENT:
        digest.update(b":row-content-v1")
        for label in restorable_labels():
            rows = live_queryset(label, makerspace.pk).order_by("pk").values_list()
            digest.update(f"\x1e{label}\x1f".encode())
            for values in rows.iterator(chunk_size=500):
                normalized = tuple(bytes(value) if isinstance(value, memoryview) else value for value in values)
                digest.update(repr(normalized).encode())
                digest.update(b"\0")
    for label in (*restorable_labels(), *KEPT_LIVE):
        pks = sorted(str(pk) for pk in live_queryset(label, makerspace.pk).values_list("pk", flat=True))
        digest.update(f"\x1e{label}\x1f{len(pks)}\x1f".encode())
        digest.update("\x1f".join(pks).encode())
    return digest.hexdigest()


def compute_preview(makerspace, archive):
    required_versions(makerspace, archive)  # refuses here when a key the archive needs cannot be opened
    snapshot_at = parse_datetime(str(archive.manifest.get("snapshot_at", "")))
    from .space_restore_apply import restore_order, staff_without_restored_membership
    ordered = restore_order(archive)
    planned = planned_skips(makerspace, archive, ordered)
    models, gone, relinked = [], {}, 0
    for label in archive.replaced_labels():
        live = set(live_queryset(label, makerspace.pk).values_list("pk", flat=True))
        archived = archive.pks(label) - planned.skipped.get(label, set())
        gone[label] = live - archived
        if live or archived:
            models.append({"label": label, "name": type_name(label), "live": len(live), "archived": len(archived),
                           "removed": len(live - archived), "added": len(archived - live)})
        relinked += _foreign_inbound(makerspace.pk, label, archived & live)
    outcome = resolve(makerspace.pk, gone, apply=False)
    outcome.blocked.extend(planned.refused)
    outcome.blocked.extend(unfit_rows(makerspace, archive, ordered, planned, connection))
    outcome.blocked.extend({"model": "accounts.User", "pk": str(pk), "field": "track",
                            "references": "makerspaces.MakerspaceMembership", "reason": "staff_after_restore_point",
                            "username": username}
                           for pk, username in staff_without_restored_membership(makerspace, archive))
    outcome.blocked.extend(mismatched_loan_links(makerspace, archive, planned))
    memberships = next((row for row in models if row["label"] == "makerspaces.MakerspaceMembership"), {})
    return {
        "snapshot_at": snapshot_at.isoformat() if snapshot_at else None,
        "models": models,
        "totals": {
            "archived_rows": sum(row["archived"] for row in models),
            "live_rows": sum(row["live"] for row in models),
            "removed_rows": sum(row["removed"] for row in models),
            "added_rows": sum(row["added"] for row in models),
        },
        "memberships": {"removed": memberships.get("removed", 0), "restored": memberships.get("added", 0)},
        "accounts": _accounts(archive),
        "money_after_restore_point": rows_after_restore_point(makerspace, MONEY_LABELS, snapshot_at),
        "money_kept": money_kept(makerspace, archive),
        "shared_card_designs_kept": shared_designs_kept(archive),
        "payment_accounts_changed": preview_change(makerspace, archive),
        "payments_without_subject": payments_without_subject(
            makerspace, archive, outcome.deleted, planned.stale.explained),
        **planned.stale.report(),
        "seats_reopened": len(outcome.nulled.get("events.EventOrderSeat.registration", ())),
        "variants_unlinked": variants_unlinked(outcome),
        "shop_sales_reapplied": shop_sales_reapplied(makerspace, archive),
        "shop_counts_to_check": shop_counts_to_check(makerspace, archive),
        "not_in_backup": rows_not_in_backup(makerspace, archive),
        "evidence_after_restore_point": len(rows_after_restore_point(makerspace, {"evidence.EvidencePhoto"}, snapshot_at)),
        "archive_references_cleared": dict(planned.cleared),
        "archive_rows_skipped": planned.counts(),
        "objects": _objects(archive),
        "inbound_relinked": relinked,
        **outcome.summary(),
        "also_deleted": also_deleted(outcome),
        "blocking": [{**row, "model_name": type_name(row["model"]), "references_name": type_name(row["references"])}
                     for row in outcome.summary()["blocking"]],
        "damaged_files": damaged_files(makerspace, archive, planned),
        "stations_to_set_up": stations_to_set_up(makerspace),
        "blocked": bool(outcome.blocked),
    }


def _foreign_inbound(makerspace_id, label, pks):
    """Rows of other spaces pointing at rows that come back; identity ids re-link them."""
    if not pks:
        return 0
    total = 0
    for model, fk in inbound_edges(label):
        for targets in batched(pks, 500):
            rows = model._base_manager.filter(**{f"{fk.attname}__in": targets}).order_by("pk")
            for ids in batched(rows.values_list("pk", flat=True).iterator(chunk_size=500), 500):
                total += len(foreign_pks(makerspace_id, model, ids))
    return total


def _accounts(archive):
    from apps.accounts.models import User

    referenced = set()
    for label in (*restorable_labels(), *KEPT_LIVE, "makerspaces.Makerspace"):
        names = user_fk_names(apps.get_model(label))
        for row in archive.rows(label) if names else ():
            referenced.update(int(row["fields"][name]) for name in names if row["fields"].get(name))
    existing = set(User.objects.filter(pk__in=referenced).values_list("pk", flat=True))
    erased = User.objects.filter(pk__in=existing, deletion_requested_at__isnull=False).count()
    # People merged since the restore point: their rows follow to the survivor (C-17).
    follow = MergeFollow(archive)
    merged = sorted((pk, follow.survivor(pk)) for pk in User._base_manager.filter(
        pk__in=existing, merged_into__isnull=False).values_list("pk", flat=True))
    return {"referenced": len(referenced), "reattributed": len(referenced - existing), "erased_since": erased,
            "merged_since": len(merged),
            "merged_followed": [{"account": str(pk), "survivor": str(to)} for pk, to in merged[:MONEY_LISTED]]}


def rows_after_restore_point(makerspace, labels, snapshot_at):
    rows = []
    for label in sorted(labels):
        made_at = MONEY_RECORDS.get(label, "created_at")
        if snapshot_at is None or not made_at:
            continue
        queryset = live_queryset(label, makerspace.pk).filter(**{f"{made_at}__gt": snapshot_at}).order_by(made_at)
        for row in queryset[:MONEY_LISTED]:
            rows.append({"model": label, "pk": str(row.pk), "created_at": getattr(row, made_at).isoformat(),
                         "amount": _amount(row), "currency": getattr(row, "currency", ""),
                         "status": getattr(row, "status", "")})
    return rows


def _amount(row):
    for name in ("amount", "total", "captured_amount", "cash_amount", "due_amount"):
        if getattr(row, name, None) is not None:
            return str(getattr(row, name))
    return ""


def rows_not_in_backup(makerspace, archive):
    """Record types this backup does not contain at all; their live rows are kept."""
    rows = [{"label": label, "name": type_name(label), "live": live_queryset(label, makerspace.pk).count()}
            for label in restorable_labels() if not archive.carries(label)]
    return [row for row in rows if row["live"]]


def money_kept(makerspace, archive):
    """Every money table the restore leaves alone, with its live rows and what the backup held."""
    rows = []
    for label in (*MONEY_RECORDS, *MONEY_PARENTS):
        live = set(live_queryset(label, makerspace.pk).values_list("pk", flat=True))
        lost = len(archive.pks(label) - live)
        if live or lost:
            rows.append({"label": label, "name": type_name(label), "live": len(live), "returned": lost})
    return rows


def _objects(archive):
    live = [item for item in archive.objects() if item.get("retention_state") != "expired"]
    return {"count": len(live), "bytes": sum(int(item.get("size") or 0) for item in live)}
