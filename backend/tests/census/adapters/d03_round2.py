"""Round-2 certificates for D03 (CENSUS-D03-CLOSE round 2). Re-derived from source on every run.

  locked_row_in_transaction  `.save()` of a Name whose every binding is a row locked with `select_for_update()` in a
                             transaction that is still open at the write (adapters/d03_rowlocks.py `locked_name`:
                             direct lock, forwarding helper, locked loop, locked mapping, or a parameter every caller
                             of which passes such a row). The write is the second half of a lock-then-write.
  model_save_delegate        `super().save(...)` inside a model's own `save()` override that reads no other row. The
                             override writes the instance it was called on; whether that instance was locked is decided
                             at each caller, and every caller's `.save()`/`create()` is itself a census site.
They never certify admission/aggregate logic or the loser's error mapping.
"""
import ast

from tests.census.adapters.d03_rowlocks import locked_name

QUERYISH = {"objects", "filter", "exclude", "count", "exists", "aggregate", "annotate", "update", "create", "delete",
            "bulk_create", "bulk_update", "refresh_from_db", "raw", "select_for_update", "first", "last", "values",
            "values_list", "get_or_create", "update_or_create", "_default_manager", "_base_manager", "cursor",
            "execute", "all", "in_bulk"}


def locked_row(site):
    return (site.kind in {"save", "save_stock_change"} and site.receiver.isidentifier()
            and locked_name(site, site.receiver))


def save_delegate(site):
    owner = site.owner
    if site.kind != "save" or site.receiver != "super()" or getattr(owner, "name", None) != "save":
        return False
    if not isinstance(site.parents.get(owner), ast.ClassDef):
        return False
    return not any(isinstance(n, ast.Attribute) and n.attr in QUERYISH for n in ast.walk(owner))


def round2_certificate(site):
    if locked_row(site):
        return "locked_row_in_transaction"
    if save_delegate(site):
        return "model_save_delegate"
    return None
