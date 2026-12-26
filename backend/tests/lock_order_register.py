"""Findings of the lock-order guard that cannot deadlock, each with the reason.

An entry holds only while its function reads exactly as reviewed (`digest`); any change brings the finding
back, and the entry is then reviewed again or removed. A reason has to say why no other path can take the
same two rows the other way round: "it has not happened" is not a reason.
"""
import ast
import hashlib

# (file under apps/, function, finding) -> (the two locks, why no other path takes them the other way, digest)
REGISTER = {
    ("accounts/services_registration.py", "register_member", "User lock needs a preceding makerspace lock"): (
        "the User row of a concurrent sign-up with the same address; no makerspace row",
        "The row was inserted moments earlier by another sign-up, so it has no membership, staff role or "
        "organization seat: no path locks a space on its behalf while holding it. This transaction takes no "
        "space after it and commits at once; its audit entry comes afterwards and names no space.",
        "f2e864437c3dc200",
    ),
    ("space_controls/onboarding.py", "approve", "makerspace lock upgrade (1 to 2)"): (
        "KEY SHARE on the inviting space, then FOR NO KEY UPDATE on the space this transaction has just created",
        "The second row is not committed yet, so no other transaction can see it or hold a lock on it, and "
        "none can therefore hold it while waiting for the inviting space.",
        "17fe256639703492",
    ),
}


def digest(tree, name):
    function = next(node for node in tree.body
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name)
    return hashlib.sha256(ast.unparse(function).encode()).hexdigest()[:16]


def unregistered(hits, trees):
    """`hits` without the reviewed ones; an entry that changed or no longer matches anything is a finding."""
    left, used = [], set()
    for hit in hits:
        location, finding = hit.split(": ", 1)
        relative = location.split(":", 1)[0]
        name = location.rsplit(" ", 1)[1]
        key = relative, name, finding
        entry = REGISTER.get(key)
        if entry and digest(trees[relative], name) == entry[2]:
            used.add(key)
        else:
            left.append(hit)
    left += [f"{key[0]} {key[1]}: registered finding changed or is gone; review tests/lock_order_register.py"
             for key in REGISTER.keys() - used]
    return left
