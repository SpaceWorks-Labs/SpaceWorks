"""What the server command says about an import besides "Imported": the counts the operator should know (B08-r3 F3).

The first count is the one the import screen shows (`TenantMigrationImports.tsx`, the verification report).
"""
from . import alert_rooms_left_out


def report_lines(report):
    """One plain line for each count above zero."""
    missing = sum(row["count"] for row in report.get("deleted_record_references") or ())
    unmatched = report.get("unresolved_audit_meta_ids") or 0
    for person in report.get("staff_roles_left_out") or ():
        yield (f"Entry {person['source_user_id']} arrived as account {person['target_user_id']} without the staff role "
               f"{person['role']}. Give it again when that person has an account.")
    pictures = report.get("pictures_left_out") or 0
    if pictures:
        yield (f"{pictures} profile picture{'s' if pictures > 1 else ''} changed during the move "
               f"and {'were' if pictures > 1 else 'was'} left out.")
    for record in report.get("files_without_records") or ():
        yield f"Moved without a file (never uploaded, or removed): {record['key']}."
    waiting = report.get("uploads_not_moved") or ()
    if waiting:
        counted = "1 upload was" if len(waiting) == 1 else f"{len(waiting)} uploads were"
        yield f"{counted} still being checked and did not move. On the old server:"
    for item in waiting:
        where = [f"event {item['event']}", item["form"] and f"form {item['form']}",
                 item["entry"] and f"entry {item['entry']}"]
        yield f"- {item['kind']} {item['record']}, {', '.join(part for part in where if part)}."
    links = report.get("organization_links") or {}
    for row in links.get("cleared", ()):
        called = f" ({row['name']})" if row["name"] else ""
        yield (f"{row['record']} {row['id']}{called} pointed to an organization on the old server; "
               "choose one here.")
    for row in links.get("left_out", ()):
        yield f"Left out because they belong to an organization: {row['count']} of {row['record']}."
    yield from alert_rooms_left_out.report_lines(report.get("alert_rooms_left_out"))
    if missing:
        yield (f"{missing} reference{'s' if missing > 1 else ''} named records that were not in the archive, "
               f"so {'they lead' if missing > 1 else 'it leads'} nowhere here.")
        for row in report["deleted_record_references"]:
            yield f"- {row['count']} from {row['record']} to {row['deleted_record']}."
    if unmatched:
        yield (f"{unmatched} id{'s' if unmatched > 1 else ''} inside the audit history could not be matched to a record, "
               f"so {'they are' if unmatched > 1 else 'it is'} kept as the old server's number.")
