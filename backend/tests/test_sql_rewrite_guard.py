"""A migration that rewrites a database function must not quietly drop part of the version before it.

0063 and 0066 each rewrote the refund guard from an older text, and a check was lost both times. Every removal
made by a redefinition is therefore listed here with its reason. Needs no database: it reads the RunSQL text of
the migrations in graph order, plus RunPython installers that only call `schema_editor.execute` (0020 and 0032
of payments). A function written any other way is not seen.
"""
import difflib
import inspect
import re
from functools import lru_cache

from django.db import migrations
from django.db.migrations.loader import MigrationLoader

RESTORE = "a member check became space_restore_member_identity (a restored space keeps merged history)"
UNIFIED = "one account per person replaced the separate staff accounts"
# (app, migration, function) is too fine for history that is frozen; one reason per migration is enough.
REASONS = {
    "accounts.0048_remove_b1_guard_branch": "the one-off staff shell restore branch was retired",
    "accounts.0049_unified_accounts_schema": UNIFIED,
    "accounts.0055_device_event_grant": "event grants joined the device context rules",
    "accounts.0063_restricted_member_device_grants": "restricted members keep their own devices",
    "backup.0019_b1_delayed_slice_merge": "delayed slice merge widened the states",
    "backup.0030_remove_archive_custody": "the custody decision columns were removed",
    "backup.0040_space_restore_insert_guards": "the restore setting was added",
    "backup.0043_space_restore_member_guards": RESTORE,
    "devices.0010_adapter_job_external_id_binding": "a placeholder job id may be bound once",
    "event_reimbursements.0005_imported_pause_budget_guards": "scope is resolved through the pool (see its docstring)",
    "events.0044_events_programme_guards": "the certificate subject guard now checks the registration's event",
    "events.0051_gf4_pii_maintenance": "the fence check moved into events_programme_pii_maintenance",
    "events.0053_programme_guard_fixes": "programme guard fixes (see its docstring)",
    "events.0056_stage_runtime": "a submitted revision survives a reassigned draft (see its docstring)",
    "events.0079_peoples_choice_guards": "people's choice payouts were added",
    "machines.0011_pooled_service_consumable_kernel": "a request carries its own space",
    "payments.0004_payment_delete_immutability": "the delete branch was restructured",
    "payments.0022_bd_r1_bills_branding": "bills were added to the document guard",
    "payments.0030_finance_cleanup_policy_receipts": "attachments carry their own space and event snapshot",
    "payments.0063_provider_refund_reversal": "LOST two capture checks: restored by 0066 and 0069",
    "payments.0066_manual_refund_guard_captures": "LOST the late provider failure: restored by 0068",
    "payments.0068_refund_guard_late_failure_again": "restores the late provider failure",
}
FUNCTION = re.compile(
    r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+([\w.\"]+)\s*\(.*?(\$\w*\$).*?\2[^;]*", re.I | re.S)
TOKEN = re.compile(r"'(?:[^']|'')*'|\w+|[^\s\w]")


class _Recorder:
    """Stands in for a schema editor: an installer's SQL is read, never run."""

    def __init__(self):
        self.statements = []

    def execute(self, sql, params=None):
        self.statements.append(str(sql))


def _installed(code):
    source = inspect.getsource(code)
    if "schema_editor.execute(" not in source or "get_model" in source or ".cursor(" in source:
        return []
    recorder = _Recorder()
    code(None, recorder)
    return recorder.statements


def _statements(operations):
    for operation in operations:
        if isinstance(operation, migrations.SeparateDatabaseAndState):
            yield from _statements(operation.database_operations)
        elif isinstance(operation, migrations.RunPython):
            yield from _installed(operation.code)
        elif isinstance(operation, migrations.RunSQL):
            sql = operation.sql
            for item in [sql] if isinstance(sql, str) else sql:
                yield item if isinstance(item, str) else item[0]


@lru_cache(maxsize=1)
def versions():
    """name -> [(migration, tokens)] in the order a new database applies them."""
    graph = MigrationLoader(None, ignore_no_migrations=True).graph
    order = dict.fromkeys(node for leaf in sorted(graph.leaf_nodes()) for node in graph.forwards_plan(leaf))
    found = {}
    for key in order:
        for sql in _statements(graph.nodes[key].operations):
            sql = re.sub(r"--[^\n]*", "", sql)
            for match in FUNCTION.finditer(sql):
                text = re.sub(r"\bOR\s+REPLACE\s+", "", match.group(0), flags=re.I)
                name = match.group(1).strip('"').lower().removeprefix("public.")
                found.setdefault(name, []).append((".".join(key), TOKEN.findall(text)))
    return found


def removals(before, after):
    matcher = difflib.SequenceMatcher(None, before, after, autojunk=False)
    return [" ".join(before[i:j]) for tag, i, j, _, _ in matcher.get_opcodes() if tag in ("delete", "replace")]


def unlisted(history, reasons):
    return [f"{migration} removes from {name}: {gone[:3]}"
            for name, items in history.items()
            for (_, before), (migration, after) in zip(items, items[1:])
            if migration not in reasons and (gone := removals(before, after))]


def test_every_removal_from_a_rewritten_function_has_a_reason():
    history = versions()
    assert len(history["payments_manual_refund_guard"]) >= 7 and len(history) > 300
    assert unlisted(history, REASONS) == []


def test_a_rewrite_from_an_older_text_is_found():
    old, new = TOKEN.findall("IF a OR b THEN RAISE; END IF"), TOKEN.findall("IF a THEN RAISE; END IF")
    assert unlisted({"guard": [("x.0001", old), ("x.0002", new)]}, {}) == ["x.0002 removes from guard: ['OR b']"]


def test_the_refund_guard_holds_every_check_it_gained():
    final = " ".join(versions()["payments_manual_refund_guard"][-1][1])
    for check in ("NEW . capture_payment_key IS DISTINCT FROM OLD . capture_payment_key",
                  "r . capture_payment_key = ''", "only a provider failure can amend a succeeded provider refund"):
        assert check in final, check
