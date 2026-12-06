"""Frozen AST format for the D03 ledger generated with Python 3.14.

Python 3.12's ast.dump includes empty list fields; 3.14 omits them. That
debugging representation must not decide whether unchanged code inherits a
review record. Keep the original compact format explicitly on both runtimes.
Only location metadata, empty lists and optional None fields are omitted;
literal None values and None entries inside lists remain significant.
"""
import ast
import hashlib


def canonical_dump(node):
    if isinstance(node, ast.AST):
        fields = []
        for name, value in ast.iter_fields(node):
            literal_none = name == "value" and isinstance(node, (ast.Constant, ast.MatchSingleton))
            if value is None and not literal_none:
                continue
            if isinstance(value, list) and not value:
                continue
            fields.append(f"{name}={canonical_dump(value)}")
        return f"{type(node).__name__}({', '.join(fields)})"
    if isinstance(node, list):
        return f"[{', '.join(canonical_dump(value) for value in node)}]"
    return repr(node)


def fingerprint(node):
    return hashlib.sha256(canonical_dump(node).encode("utf-8")).hexdigest()
