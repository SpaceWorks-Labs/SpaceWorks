"""Round 16: the event website section-provider registry is closed and empty, so `project_provider` reads no switch.

`website_section_registry.project_provider` reads `provider.feature` for a provider looked up in `_providers`. That dict is
filled only by `register(SectionProvider(...))`. This resolver derives, from the product source on every run, that:
* no other module that names the registry imports `register` (or any name other than `validate_options`) from it, imports
  the registry module itself as an object, or mentions `SectionProvider`, `_providers` or `project_provider`;
* inside the registry module `_providers` is written only by `register`, and `register` has no caller in that module;
* nothing calls `project_provider` (a registered provider could only be read through it).
A new registration, caller or import re-opens the expression (the resolver answers None), so it can never rot silently.
"""
import ast

from tests.census.caller_keys_census_D13 import _sources
from tests.census.reader_keys_census_D13 import BACKEND

REGISTRY = 'apps/events/website_section_registry.py'
MODULE = 'website_section_registry'
ALLOWED_IMPORTS = {'validate_options'}


def _names(node):
    return {getattr(n, 'id', None) or getattr(n, 'attr', None) for n in ast.walk(node)
            if isinstance(n, (ast.Name, ast.Attribute))}


def provider_registry_is_empty():
    for path, source in _sources():
        relative = path.relative_to(BACKEND).as_posix()
        tree = ast.parse(source)
        if relative == REGISTRY:
            writers = [n for n in ast.walk(tree) if isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Store)
                       and isinstance(n.value, ast.Name) and n.value.id == '_providers']
            register = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'register')
            inside = {id(n) for n in ast.walk(register)}
            if any(id(w) not in inside for w in writers) or len(writers) != 1:
                return False
            if any(isinstance(n, ast.Call) and (getattr(n.func, 'id', None) or getattr(n.func, 'attr', None)) in
                   {'register', 'project_provider'} for n in ast.walk(tree)):
                return False
            continue
        if MODULE not in source:
            continue  # a module that never names the registry cannot import, construct or call anything of it
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.module or '').split('.')[-1] == MODULE:
                if any(alias.name not in ALLOWED_IMPORTS for alias in node.names):
                    return False
            elif isinstance(node, ast.ImportFrom) and any(alias.name == MODULE for alias in node.names):
                return False
            elif isinstance(node, ast.Import) and any(alias.name.split('.')[-1] == MODULE for alias in node.names):
                return False
        if {'SectionProvider', '_providers', 'project_provider'} & _names(tree):
            return False
    return True
