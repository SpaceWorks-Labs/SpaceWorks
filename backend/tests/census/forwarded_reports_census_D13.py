"""Closed keyword forwarding at report constructor wrappers; never execute a registry."""
import ast

from tests.census.caller_keys_census_D13 import _sources, call_keys
from tests.census.discovery_census_D13 import imported_constants
from tests.census.reader_keys_census_D13 import BACKEND


def forwarded_fields(path, owner, call):
    fields = {}
    for keyword in call.keywords:
        if keyword.arg is not None:
            continue
        assert (isinstance(owner, ast.FunctionDef) and owner.args.kwarg is not None
                and isinstance(keyword.value, ast.Name)
                and keyword.value.id == owner.args.kwarg.arg), (path, call.lineno, 'unknown report keyword expansion')
        module = '.'.join(path.relative_to(BACKEND).with_suffix('').parts)
        for field in ('required_modules', 'required_feature'):
            values = set()
            for source_path, source in _sources():
                if owner.name not in source:
                    continue
                found, unknown = call_keys(source, '.'.join(source_path.relative_to(BACKEND).with_suffix('').parts),
                    (module, owner.name), None, field, default='', constants=imported_constants(source_path))
                assert not unknown, (source_path, owner.name, field, unknown)
                values.update(found - {''})
            fields[field] = tuple(sorted(values))
    return fields
