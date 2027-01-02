"""What staff may read of stored answers, whatever the form belongs to (decisions 2329 and 2358).

The form promises the person who may read each answer. A list, an export or a notice therefore only NAMES a private
answer (`withheld`), and the sensitive ones are read one record at a time by finance staff, each look audited.
The caller works out the rights (`reading_rights`), because each domain knows its own form history.
Version 1 forms have no private questions, so their answers pass unchanged.
"""
import json

from .sensitive_policy import permitted_questions


def snapshot_rows(snapshot):
    prior = json.loads(snapshot) if isinstance(snapshot, str) else snapshot
    rows = prior.get("answers") if isinstance(prior, dict) else None
    return [row for row in rows or [] if isinstance(row, dict)]


def versioned(snapshot):
    """The stored document, or None when it is not a version 2 one."""
    value = json.loads(snapshot) if isinstance(snapshot, str) and snapshot else snapshot
    return value if isinstance(value, dict) and value.get("version") == 2 else None


def reading_rights(answered, today):
    """(ids staff may read in a list, ids finance may read): the question as answered AND as it stands today."""
    earlier, current = {"questions": list(answered)}, {"questions": list(today)}
    return tuple({question["id"] for question in permitted_questions(earlier, viewer=viewer, current_schema=current)}
                 for viewer in ("organizer", "finance"))


def listed(document, rights, *, always=frozenset()):
    """The answers for a list: a private one keeps its question and says `withheld`, without its text.

    `always`: ids the form's own promise lets the listing staff open, such as a file on a membership application."""
    (shared, private), rows = rights, []
    for row in snapshot_rows(document):
        sensitive = bool(row.get("sensitive")) or row.get("id") in private
        closed = sensitive or row.get("shared") is False or "derivation_id" in row
        if row.get("id") in always or (row.get("id") in shared and not closed):
            rows.append({key: value for key, value in row.items() if key != "shared"})
            continue
        rows.append({**{key: row[key] for key in ("id", "label", "type") if key in row}, "withheld": True,
                     **({"sensitive": True} if sensitive else {})})
    return {**document, "answers": rows}


def withheld_ids(listed_snapshot):
    return {row["id"] for row in snapshot_rows(listed_snapshot) if row.get("withheld")}


def private_answers_state(listed_snapshot, *, can_read):
    """What a row says about its sensitive answers: `none`, `stored`, or `readable` by this caller."""
    if not any(row.get("withheld") and row.get("sensitive") for row in snapshot_rows(listed_snapshot)):
        return "none"
    return "readable" if can_read else "stored"


def _finance_value(row):
    """A file is named, not opened: its own routes decide who may read the bytes."""
    if row.get("type") == "file":
        return [{} for _reference in row.get("value") or []]
    return bool(row.get("value")) if row.get("type") == "asset_reference" else row.get("value")


def finance_rows(document, rights):
    """The text of the sensitive answers of ONE record. The caller authorizes finance and audits the look."""
    _shared, private = rights
    return [{**{key: row[key] for key in ("id", "label", "type", "display_labels") if key in row},
             "value": _finance_value(row), "sensitive": True}
            for row in snapshot_rows(document) if "value" in row and (row.get("sensitive") or row.get("id") in private)]
