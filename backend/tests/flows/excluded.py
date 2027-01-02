"""State-changing surfaces that are NOT edit flows (decision 1123), each with its reason.

Nothing is exempted silently: an entry here needs a reason a reviewer can disagree with. Keys are the
same shape as ``EDIT_FLOW_MATRIX``; prefixes match the normalised route.
"""
from __future__ import annotations

EXCLUDED: dict = {
    ("command", "preflight_upgrade"): "Reads the old data in a read-only transaction before an update; it changes nothing.",
    ("command", "migrate"): "Django's own schema migration with a progress counter, run by the updater: not an edit of a record by a user.",
}

# route-name regex -> reason (full, namespaced route name)
EXCLUDED_NAME_PATTERNS: list = [
    (r"^admin:\w+_(changelist|add|change|delete|history)$",
     "Django model-admin CRUD pages: the state changes ride the registered admin actions (control-action keys) and the admin census."),
    (r"^admin:(index|search|view_on_site)$", "Django admin chrome pages: no state change of their own."),
    (r"^docs-root$", "Static API-docs redirect page: no state change."),
]

# route prefix -> reason
EXCLUDED_PREFIXES: dict = {
    "/api/v1/webhooks/": "Inbound provider webhooks: signature-verified and driven by the webhook census, not edited by a user.",
}
