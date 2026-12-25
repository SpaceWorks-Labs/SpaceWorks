"""What the server command says about an import besides "Imported": the counts the operator should know (B08-r3 F3).

The first count is the one the import screen shows (`TenantMigrationImports.tsx`, the verification report).
"""


def report_lines(report):
    """One plain line for each count above zero."""
    missing = sum(row["count"] for row in report.get("deleted_record_references") or ())
    unmatched = report.get("unresolved_audit_meta_ids") or 0
    if missing:
        yield (f"{missing} reference{'s' if missing > 1 else ''} named records that were not in the archive, "
               f"so {'they lead' if missing > 1 else 'it leads'} nowhere here.")
    if unmatched:
        yield (f"{unmatched} id{'s' if unmatched > 1 else ''} inside the audit history could not be matched to a record, "
               f"so {'they are' if unmatched > 1 else 'it is'} kept as the old server's number.")
