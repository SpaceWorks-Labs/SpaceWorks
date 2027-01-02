"""A fingerprint of a piece of code that is the same on every Python version.

``ast.dump`` writes empty lists on Python 3.12 and leaves them out from 3.13 on, so a
fingerprint made from it on one version refused unchanged code on another: every space
export would stop on a server whose Python differs from the one that made the list.
"""

import ast
import hashlib


def canonical_dump(node):
    """Every filled field; only empty lists and optional fields without a value are left out."""
    if isinstance(node, ast.AST):
        fields = [
            f"{name}={canonical_dump(value)}"
            for name, value in ast.iter_fields(node)
            if not (isinstance(value, list) and not value)
            and not (value is None and getattr(type(node), name, ...) is None)
        ]
        return f"{type(node).__name__}({', '.join(fields)})"
    if isinstance(node, list):
        return f"[{', '.join(canonical_dump(item) for item in node)}]"
    return repr(node)


def code_fingerprint(node):
    return hashlib.sha256(canonical_dump(node).encode()).hexdigest()
