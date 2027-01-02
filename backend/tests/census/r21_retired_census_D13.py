"""Round 17: the retired certification HTTP surface answers 410 before any handler runs (reviewed N/A with a checked premise).

`RetiredCertificationView.initial` raises `CertificationsRetired` (status 410) unconditionally and DRF's `APIView.dispatch`
calls `initial` before it looks up the handler, so a class whose FIRST base is the mixin and which overrides none of
`initial`, `dispatch`, `as_view`, `http_method_not_allowed` can never run a handler body. The module read in
`views_certification_types._resolved_type` is reached only from such handlers (directly, or through a top-level helper whose
own callers are such handlers). `retired_premise()` re-derives all of this
from source on every run; a new caller, an override or a changed mixin makes it False and re-opens the four obligations.
"""
import ast

from tests.census.caller_keys_census_D13 import _sources
from tests.census.reader_keys_census_D13 import BACKEND

MIXIN = 'RetiredCertificationView'
OVERRIDES = {'initial', 'dispatch', 'as_view', 'http_method_not_allowed'}
RETIRED_VIEWS = (('apps/admin_api/views_certification_grants.py', 'CertificationGrantRevokeView'),
                 ('apps/admin_api/views_certification_types.py', 'CertificationTypeListCreateView'))
HELPERS = ('_resolved_type',)
SITES = (('apps/admin_api/views_certification_grants.py', 'CertificationGrantRevokeView.post', 'machines'),
         ('apps/admin_api/views_certification_types.py', 'CertificationTypeListCreateView.get', 'machines'),
         ('apps/admin_api/views_certification_types.py', 'CertificationTypeListCreateView.post', 'machines'),
         ('apps/admin_api/views_certification_types.py', '_resolved_type', 'machines'))
REASON = ('NA: the handler belongs to the retired certification surface (RetiredCertificationView raises 410 in initial() before '
          'any handler or helper runs, and _resolved_type has only such callers), so no request reaches this line')


def _is_retired(tree, name):
    cls = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name), None)
    return bool(cls and cls.bases and getattr(cls.bases[0], 'id', None) == MIXIN
                and not any(isinstance(n, ast.FunctionDef) and n.name in OVERRIDES for n in cls.body))


def _mixin_refuses():
    tree = ast.parse((BACKEND / 'apps/machines/retired.py').read_text(encoding='utf-8'))
    exception = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'CertificationsRetired'), None)
    mixin = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == MIXIN), None)
    initial = next((n for n in (mixin.body if mixin else ()) if isinstance(n, ast.FunctionDef) and n.name == 'initial'), None)
    status = next((ast.unparse(n.value) for n in (exception.body if exception else ()) if isinstance(n, ast.Assign)
                   and any(getattr(t, 'id', None) == 'status_code' for t in n.targets)), None)
    return bool(initial) and [ast.unparse(s) for s in initial.body] == ['raise CertificationsRetired()'] and status == '410'


def _callers_are_retired(name, seen=()):
    """Every use of `name` is a call inside a retired view class, or inside a top-level function whose own uses are."""
    if name in seen:
        return True
    for path, source in _sources():
        if name not in source:
            continue
        tree = ast.parse(source)
        parents = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
        for node in ast.walk(tree):
            if not (isinstance(node, (ast.Name, ast.Attribute)) and getattr(node, 'id', getattr(node, 'attr', None)) == name):
                continue
            parent = parents.get(node)
            if not (isinstance(parent, ast.Call) and parent.func is node):
                return False
            ancestor = parent
            while ancestor in parents and not isinstance(ancestor, ast.ClassDef) and not (
                    isinstance(ancestor, ast.FunctionDef) and isinstance(parents.get(ancestor), ast.Module)):
                ancestor = parents[ancestor]
            if isinstance(ancestor, ast.ClassDef):
                if not _is_retired(tree, ancestor.name):
                    return False
            elif isinstance(ancestor, ast.FunctionDef):
                if not _callers_are_retired(ancestor.name, seen + (name,)):
                    return False
            else:
                return False
    return True


def retired_premise():
    trees = {path: ast.parse((BACKEND / path).read_text(encoding='utf-8')) for path, _ in RETIRED_VIEWS}
    return (_mixin_refuses() and all(_is_retired(trees[path], name) for path, name in RETIRED_VIEWS)
            and all(_callers_are_retired(name) for name in HELPERS))


def retired_proofs():
    return {(path, function, key): REASON for path, function, key in SITES}
