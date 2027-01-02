"""Interprocedural row-lock certificates for D03 (CENSUS-D03 round 3). Re-derived from source on every run.

The lexical certificates refuse a site whose lock or transaction lives in another frame. These follow the call graph
(`d03_callgraph` + `d03_params`): every resolved caller must prove the premise, an unresolved or unlocked one refuses,
and the path is bounded (`MAX_DEPTH`). All three certify only `row.save()` / `save_stock_change(row)` where `row` is the
very object that was locked; none certifies admission/aggregate logic or the loser's error mapping.

  helper_locked_row    in the site's own lexical atomic block the receiver is bound from a helper that returns a
                       `select_for_update()` row (the helper's body is read, not its name); a helper that opens its own
                       plain default-database `atomic()` only adds a savepoint, which a normal return releases without
                       dropping the lock (a swallowing `except`, yield, commit or pk rewrite in it still refuses).
  caller_locked_row    the receiver is a parameter (or `self`), the function is undecorated and only ever called, and
                       EVERY resolved call passes a row locked in the caller's transaction: its lexical atomic block, or
                       a transaction every one of the caller's own callers opened (depth <= MAX_DEPTH). A public method
                       qualifies only on a plain model class and when its name is defined once repo-wide.
  caller_atomic_row    the row is locked in the site's own function with no lexical atomic block there, and every
                       resolved call of that function is inside an atomic block (or of a function proven the same way),
                       so the lock is taken in, and held until the end of, a transaction the caller opened.
"""
import ast
from types import SimpleNamespace

from tests.census.adapters.d03_params import atomic_entry
from tests.census.adapters.d03_rowlocks import locked_name, params


def flagged(site, **flags):
    return SimpleNamespace(node=site.node, owner=site.owner, parents=site.parents, path=site.path,
                           receiver=site.receiver, kind=site.kind, **flags)


def row_site(site):
    return (site.kind in {"save", "save_stock_change"} and site.receiver.isidentifier()
            and isinstance(site.owner, (ast.FunctionDef, ast.AsyncFunctionDef)))


def helper_locked_row(site):
    if site.receiver in params(site.owner):
        return False  # a parameter's lock is the callers' (caller_locked_row)
    return locked_name(flagged(site, nested_ok=True), site.receiver)


def caller_locked_row(site):
    if site.receiver not in params(site.owner):
        return False
    return locked_name(flagged(site, caller_atomic=True, nested_ok=True), site.receiver)


def caller_atomic_row(site):
    from tests.census.adapters.d03_cmscope import atomic_scope
    if site.receiver in params(site.owner) or not locked_name(flagged(site, caller_atomic=True, nested_ok=True), site.receiver):
        return False
    if atomic_scope(site.node, site) is not None:
        return True  # lock and write share one lexical block: nothing is left to the callers
    return atomic_entry(site.owner, site.path, isinstance(site.parents.get(site.owner), ast.Module))


def callers_certificate(site):
    from tests.census.adapters.d03_nondb import non_model_save
    if non_model_save(site):
        return "non_model_save"
    if not row_site(site):
        return None
    if helper_locked_row(site):
        return "helper_locked_row"
    if caller_locked_row(site):
        return "caller_locked_row"
    if caller_atomic_row(site):
        return "caller_atomic_row"
    return None
