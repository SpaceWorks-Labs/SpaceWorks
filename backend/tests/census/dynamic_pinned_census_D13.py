"""Six reads whose key set is pinned from the reader's own source.

* `verify_installation`: `channel` is only what the guard above the read lets through (`channel not in {...}`).
* Five `module_available(key)` reads: they ask whether this DEPLOYMENT ships the module's app. `module_available` takes
  no makerspace, so no tenant switch can change the line: it is not a switch read (empty key set). The premise is
  re-derived on every run; a tenant switch call on the line, or a makerspace argument, answers None again.
"""
import ast

from tests.census.dynamic_channels_census_D13 import NO_MATCH
from tests.census.reader_keys_census_D13 import BACKEND

SLACK = 'apps/integrations/notification_slack_installation.py'
DEPLOYMENT_READS = frozenset({
    ('apps/makerspaces/setup_areas_web.py', '_missing', 'key'),
    ('apps/makerspaces/setup_areas_web.py', 'area_rows', 'module'),
    ('apps/makerspaces/setup_areas_web.py', 'web_answers', 'key'),
    ('apps/makerspaces/space_pack_export.py', 'split_unshipped', 'key'),
    ('apps/admin_api/views_platform_defaults.py', 'module_defaults', 'module.key'),
})


def _tree(path):
    return ast.parse((BACKEND / path).read_text(encoding='utf-8'))


def _function(path, name):
    return next((n for n in ast.walk(_tree(path)) if isinstance(n, ast.FunctionDef) and n.name == name), None)


def deployment_premise(path, function, expression):
    from tests.census.r25_na_a_census_D13 import HELPERS
    helper = _function(HELPERS, 'module_available')
    if [a.arg for a in helper.args.args] != ['key']:
        return False
    used = {n.id for n in ast.walk(helper) if isinstance(n, ast.Name)}
    if used & {'module_enabled', 'enabled_modules', 'feature_enabled'} or 'runtime_active' not in used:
        return False
    node = _function(path, function)
    reads = [c for c in ast.walk(node) if isinstance(c, ast.Call) and getattr(c.func, 'id', None) == 'module_available'
             and c.args and ast.unparse(c.args[0]) == expression] if node else []
    return bool(reads)


def installation_channels():
    node = _function(SLACK, 'verify_installation')
    guards = [c for c in ast.walk(node) if isinstance(c, ast.Compare) and ast.unparse(c.left) == 'channel'
              and isinstance(c.ops[0], ast.NotIn) and isinstance(c.comparators[0], ast.Set)]
    raises = [n for n in node.body if isinstance(n, ast.If) and isinstance(n.body[0], ast.Raise)]
    if len(guards) != 1 or not any(guards[0] in ast.walk(n.test) for n in raises):
        return None
    values = [getattr(item, 'value', None) for item in guards[0].comparators[0].elts]
    return set(values) if all(isinstance(value, str) for value in values) else None


def pinned_keys(path, function, kind, expression):
    if (path, function, expression) in DEPLOYMENT_READS and kind == 'module':
        return set() if deployment_premise(path, function, expression) else None
    if (path, function, kind, expression) == (SLACK, 'verify_installation', 'module', 'channel'):
        return installation_channels()
    return NO_MATCH
