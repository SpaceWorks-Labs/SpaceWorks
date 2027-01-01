"""Roll one makerspace back to a per-space archive in ONE database transaction.

The caller owns the transaction, the makerspace row lock and the source gate. Inside it:
immutable-row deletion is authorized for this transaction only (the
``app.allow_immutable_delete`` GUC: foreign keys stay on and deferred), the space's
dataset rows are replaced by the archive's with identical primary keys, append-only
records are kept, and every reference into a removed row is resolved or blocks
(``space_restore_graph``). Any failure rolls every row back.
"""

from collections import defaultdict

from django.apps import apps
from django.db import DatabaseError, connection

from apps.tenant_migration.dependency_order import topologically_sort_models

from .space_restore_checks import loan_links_refused, mismatched_loan_links, require_sound_files
from .space_restore_fit import unfit_rows
from .space_restore_graph import in_lock_order, raw_delete, resolve
from .space_restore_guards import PointerDeferral, parents_first, restoring_space
from .space_restore_keys import reopen_archive_keys
from .space_restore_org_cards import shared_designs_kept
from .space_restore_plan import (
    KEPT_LIVE,
    MAKERSPACE_KEEP_LIVE,
    SpaceRestoreError,
    live_queryset,
    prepared_record,
)
from .space_restore_sealing import RowSealer
from .space_restore_skips import ArchiveSkips, planned_skips, returning_rows
from .space_restore_stock import reapply, shop_counts_to_check, shop_sales_reapplied, variants_unlinked
from .space_restore_refunds import release_ended_loans
from .space_restore_subjects import payments_without_subject, reopen_cleared_seats
from .space_restore_users import UserRemap, rescrub_deleted_accounts
from .space_restore_withdrawals import erase_again


def apply_space_restore(makerspace, archive, *, spare=None):
    """Replace ``makerspace``'s rows with ``archive``'s; return the restore report.

    ``spare`` is the key a space without one gets if a plain value has to be sealed (``space_restore_sealing``).
    """
    if archive.makerspace_id != makerspace.pk:
        raise SpaceRestoreError("wrong_space", "The archive belongs to a different makerspace.")
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL app.allow_immutable_delete = 'on'")
        # Staff memberships are replaced (deleted and re-inserted with the same id); the
        # account guards admit that only inside this exact tenant's purge context.
        cursor.execute("SELECT set_config('app.account_retirement_makerspace_id', %s, true)",
                       [str(makerspace.pk)])
        cursor.execute("SET CONSTRAINTS ALL DEFERRED")
    from .space_restore_preview import also_deleted

    blocked = staff_without_restored_membership(makerspace, archive)
    if blocked:
        raise SpaceRestoreError("staff_after_restore_point",
                                "Staff roles granted after the restore point must be revoked first.")
    require_sound_files(archive)  # no row is committed for a file that is not there
    if mismatched_loan_links(makerspace, archive):
        raise loan_links_refused()
    reopen_archive_keys(makerspace, archive)
    # A type the backup does not contain keeps its live rows; the preview named each one.
    labels = archive.replaced_labels()
    models = restore_order(archive)
    users = UserRemap(makerspace, archive)
    report = {"replaced": {}, "restored": {}, "kept_live": {}}
    # Ownership predicates join through parents (a registration through its event), so
    # every live set is read, and every reference into a removed row resolved, BEFORE any
    # row is deleted.
    live = {label: set(live_queryset(label, makerspace.pk).values_list("pk", flat=True)) for label in labels}
    planned = planned_skips(makerspace, archive, models)
    if planned.refused:
        raise SpaceRestoreError("dangling_references", "Rows in the backup need something that was deleted since.")
    if unfit_rows(makerspace, archive, models, planned, connection):
        raise SpaceRestoreError("value_taken", "Values in the backup are used by other records now.")
    gone = {label: live[label] - (archive.pks(label) - planned.skipped.get(label, set())) for label in labels}
    # Named before the rows go, so that the report still knows whose they were.
    before = resolve(makerspace.pk, gone, apply=False)
    subjects = payments_without_subject(makerspace, archive, before.deleted, planned.stale.explained)
    unlinked, unclear = variants_unlinked(before), shop_counts_to_check(makerspace, archive)
    if unlinked:
        from apps.inventory.availability_shop_restore import unlink_variants
        unlink_variants([row["pk"] for row in unlinked])
    sales = shop_sales_reapplied(makerspace, archive)
    outcome = resolve(makerspace.pk, gone, apply=True)
    if outcome.blocked:
        raise SpaceRestoreError("dangling_references", "Rows outside this space still point at rows the restore removes.")
    for label in in_lock_order(labels):  # a delete locks its rows: parents first, as everywhere else
        raw_delete(apps.get_model(label), live[label])
        report["replaced"][label] = len(live[label])
    skips, pointers = ArchiveSkips(planned.missing, stale=planned.stale), PointerDeferral()
    sealer = RowSealer(makerspace.pk, archive, spare)
    with restoring_space(makerspace.pk):
        for model in models:
            report["restored"][model._meta.label] = _insert(model, archive, users, skips, pointers, sealer)
        pointers.apply()
    release_ended_loans(planned.stale.changes, archive)
    report["skipped"] = skips.counts()
    report["archive_references_cleared"] = dict(skips.cleared)
    _restore_makerspace_row(makerspace, archive, users)
    _relink_external(archive)
    report.update(outcome.summary())
    report["also_deleted"] = also_deleted(outcome)
    report["payments_without_subject"] = subjects
    report.update(planned.stale.report())
    report["variants_unlinked"] = unlinked
    report["shop_counts_to_check"] = unclear
    report["shared_card_designs_kept"] = shared_designs_kept(archive)
    report["shop_sales_reapplied"] = reapply(sales)
    report["seats_reopened"] = reopen_cleared_seats(outcome.nulled.get("events.EventOrderSeat.registration", ()))
    report["removed"] = {label: len(pks) for label, pks in gone.items() if pks}
    erase_again(makerspace, planned.stale.erased_memberships, planned.stale.erased_guests)
    report["accounts_rescrubbed"] = rescrub_deleted_accounts(makerspace, users.referenced)
    report["users_reattributed"] = users.reattributed
    report["merges_followed"] = users.followed_merges
    report["merged_rows_kept_on_shells"] = users.merges.kept_on_shell
    _rebuild_blind_indexes(makerspace)
    try:
        with connection.cursor() as cursor:
            # Prove every deferred key and membership rule now, as a typed failure.
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
    except DatabaseError as exc:
        raise SpaceRestoreError("integrity_check_failed",
                                f"The restored rows do not satisfy a database rule: {str(exc).splitlines()[0][:300]}") from None
    return report


def restore_order(archive):
    """The types a restore inserts, each after everything its rows and guards need."""
    return topologically_sort_models(
        [apps.get_model(label) for label in (*archive.replaced_labels(), *KEPT_LIVE)])


def staff_without_restored_membership(makerspace, archive):
    """People holding an ACTIVE staff-track row here that the archive does not carry.

    Staff added after the restore point block the restore until the superadmin revokes
    their role (#144c, no auto-retire): the restore would otherwise delete the row. An
    archive written before staff-track rows were captured carries none, so it blocks
    instead of silently removing the space's staff.
    """
    from apps.makerspaces.models import MakerspaceMembership

    archived = archive.pks("makerspaces.MakerspaceMembership")
    return list(MakerspaceMembership.staff_tracks.filter(makerspace=makerspace, status="active")
                .exclude(pk__in=archived).order_by("user_id")
                .values_list("user_id", "user__username").distinct())


def _insert(model, archive, users, skips, pointers, sealer):
    label = model._meta.label
    rows = returning_rows(model, archive)
    live = {str(row["pk"]) for row in archive.kept_live(label)}
    # A kept table may hold a newer row under the same number or name: the live one wins.
    on_conflict = " ON CONFLICT DO NOTHING" if label in KEPT_LIVE else ""
    quote = connection.ops.quote_name
    count = 0
    with connection.cursor() as cursor:
        for record in parents_first(model, rows):
            archived = None if str(record["pk"]) in live else record["fields"]
            record = skips.admit(model, users.remap(model, record))
            if record is None:
                continue
            record = sealer.seal(model, record, archived)
            columns, values = prepared_record(model, pointers.strip(model, record), connection)
            try:
                cursor.execute(
                    f"INSERT INTO {quote(model._meta.db_table)} ({', '.join(quote(c) for c in columns)}) "
                    f"VALUES ({', '.join(['%s'] * len(values))})" + on_conflict,
                    values,
                )
            except DatabaseError as exc:  # the whole transaction rolls back; name the row
                raise SpaceRestoreError("integrity_check_failed", f"{label} row {record['pk']} cannot be restored: "
                                        f"{str(exc).splitlines()[0][:240]}") from None
            count += cursor.rowcount
    return count


def _restore_makerspace_row(makerspace, archive, users):
    rows = archive.rows("makerspaces.Makerspace")
    if len(rows) != 1:
        raise SpaceRestoreError("archive_unreadable", "The archive must carry exactly one makerspace row.")
    record = users.remap(makerspace.__class__, rows[0])
    record = {**record, "fields": {name: value for name, value in record["fields"].items()
                                   if name not in MAKERSPACE_KEEP_LIVE}}
    columns, values = prepared_record(makerspace.__class__, record, connection)
    pairs = [(column, value) for column, value in zip(columns, values, strict=True)
             if column != makerspace._meta.pk.column]
    quote = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(
            f"UPDATE {quote(makerspace._meta.db_table)} SET "
            + ", ".join(f"{quote(column)} = %s" for column, _value in pairs)
            + f" WHERE {quote(makerspace._meta.pk.column)} = %s",
            [value for _column, value in pairs] + [makerspace.pk],
        )


def _relink_external(archive):
    """Re-apply cross-space makerspace links the slice nulled at its boundary (#113)."""
    from apps.makerspaces.models import Makerspace

    pending = defaultdict(list)
    for item in archive.external_references():
        if "field_preimage" not in item or "row_pk" not in item:
            continue
        label, field_name = item["type"].rsplit(".", 1)
        if label.lower() == "operations.stocktransfer" and field_name in {"source", "destination"}:
            field_name = f"{field_name}_makerspace"
        pending[(label, field_name)].append((item["row_pk"], item["field_preimage"]))
    live_spaces = set(Makerspace.objects.values_list("pk", flat=True))
    quote = connection.ops.quote_name
    with connection.cursor() as cursor:
        for (label, field_name), items in pending.items():
            model = apps.get_model(label)
            if model._meta.label in KEPT_LIVE:
                continue
            column = model._meta.get_field(field_name).column
            for row_pk, related in items:
                if related in live_spaces:
                    cursor.execute(
                        f"UPDATE {quote(model._meta.db_table)} SET {quote(column)} = %s "
                        f"WHERE {quote(model._meta.pk.column)} = %s", [related, row_pk],
                    )


def _rebuild_blind_indexes(makerspace):
    from apps.encryption.models import PiiBlindIndex
    from apps.tenant_migration.blind_indexes import rebuild_blind_indexes

    PiiBlindIndex.objects.filter(makerspace=makerspace).delete()
    rebuild_blind_indexes(makerspace)
