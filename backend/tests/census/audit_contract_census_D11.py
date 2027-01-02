"""Exact audit deltas; wrapper actions also have a reviewed presentation policy."""
from apps.audit.models import AuditLog
from apps.audit.presentation_catalog import PRESENTATION_CATALOG, WRAPPER_SITE_PREFIXES


def assert_documented(actions):
    # The presentation guard explicitly supports dynamic wrappers. For example,
    # booking.approved has a reviewed booking.* policy rather than a label entry.
    # This does not infer the expected action: every caller supplies an exact list.
    prefixes = tuple(prefix for group in WRAPPER_SITE_PREFIXES.values() for prefix in group)
    assert all(action in PRESENTATION_CATALOG or action.startswith(prefixes) for action in actions), actions


def audit_rows():
    return list(AuditLog.objects.order_by("pk").values())


def assert_delta(before, expected):
    assert_documented(expected)
    ids = {row["id"] for row in before}
    # No namespace, actor or tenant filter: unexpected cross-module writes count.
    after = audit_rows()
    assert [row for row in after if row["id"] in ids] == before
    # The row-level security capability row is sampled, once per process: which test meets it depends on test order.
    emitted = [row["action"] for row in after if row["id"] not in ids and row["action"] != "rls.capability_used"]
    assert emitted == list(expected), {"emitted": emitted, "expected": list(expected)}
