"""Complete leaf probes for collections stored in one model JSON column.

Nested model serializers still need child-row effects. Only ordinary typed
ListField/DictField decoders join this family; new custom children fail closed.
"""
from copy import deepcopy

from rest_framework import serializers as s
from rest_framework.exceptions import APIException

from tests.census.adapters.d09_construction import field_candidates
from tests.census.adapters.d09_fields import numeric_text_code
from tests.census.adapters.d09_text import text_contract
from tests.census.corpus_census_D09 import NESTED, TEXT_CORPUS, UNKNOWN, invalid_contract, opaque_json
from tests.census.generated_source_census_D11 import SourceGap


def supported(field, path, scalars):
    if type(field) in {s.ListField, s.DictField}:
        if type(field) is s.ListField and (field.min_length or 0) > 16:
            raise SourceGap(f"{path}: collection minimum needs a bounded domain fixture")
        supported(field.child, path + "[]" if type(field) is s.ListField else path + ".*", scalars)
    elif type(field) not in scalars and not (
            type(field) is s.JSONField and not field.validators and not field.binary):
        raise SourceGap(f"{path}: complete HTTP oracle for {type(field).__module__}.{type(field).__name__} not supplied")
    invalid_contract(field)


def nodes(field, world, path=()):
    """One valid nonempty witness exposes every reachable declared child."""
    if type(field) in {s.ListField, s.DictField}:
        if type(field) is s.ListField and field.max_length == 0:
            yield path, field, []
            return  # The declared grammar admits no child positions.
        if type(field) is s.ListField and (field.min_length or 0) > 16:
            raise SourceGap(f"{path}: collection minimum needs a bounded domain fixture")
        child = tuple(nodes(field.child, world, (*path, 0 if type(field) is s.ListField else "d09")))
        witness = deepcopy(child[0][2])
        value = ([deepcopy(witness) for _ in range(max(field.min_length or 0, 1))]
                 if type(field) is s.ListField else {"d09": witness})
        try:
            field.run_validation(deepcopy(value))
        except APIException as error:
            raise SourceGap(f"{path}: collection witness needs domain facts: {error.get_codes()}") from error
        yield path, field, value
        yield from child
    else:
        for value in field_candidates(field, world, str(path)):
            try:
                field.run_validation(deepcopy(value))
            except APIException:
                continue
            yield path, field, value
            return
        raise SourceGap(f"{path}: no validated child witness")


def changed(base, path, value):
    if not path:
        return deepcopy(value)
    result = deepcopy(base)
    target = result
    for part in path[:-1]:
        target = target[part]
    target[path[-1]] = deepcopy(value)
    return result


def wrapped(path, errors):
    for part in reversed(path):
        errors = {part: errors}
    return errors


def probes(name, field, world):
    from tests.census.generated_corpus_census_D09 import Probe

    entries = tuple(nodes(field, world))
    base = entries[0][2]
    yield Probe("collection:" + name, {name: base})
    if type(field) is s.DictField:
        for key, value in TEXT_CORPUS:
            yield Probe(f"key:{name}:{key}", {name: {value: deepcopy(base["d09"])}})
    for path, child, _value in entries[1:]:
        label = name + "".join(f"[{part}]" for part in path)

        def probe(kind, value, errors=None):
            return Probe(f"{kind}:{label}", {name: changed(base, path, value)},
                         errors={name: wrapped(path, errors)} if errors else None)

        invalid, code = invalid_contract(child)
        for index, value in enumerate(invalid):
            yield probe(f"type:{index}", value, [code])
        yield probe("null", None, None if child.allow_null else ["null"])
        for key, value in TEXT_CORPUS:
            if isinstance(child, s.ChoiceField):
                errors = [] if value in child.choices else ["invalid_choice"]
            elif isinstance(child, s.CharField):
                _decoded, errors = text_contract(child, key, value)
            elif opaque_json(child):
                errors = []
            else:
                errors = [numeric_text_code(child, value, code)]
            yield probe("text:" + key, value, list(errors))
        if opaque_json(child):
            yield probe("json-document", {UNKNOWN: NESTED, "text": dict(TEXT_CORPUS)})
        if type(child) is s.DictField:
            # Dict keys are data, so hostile keys must survive exactly through
            # the same complete row/response/detail projection as their values.
            for key, value in TEXT_CORPUS:
                yield probe("key:" + key, {value: deepcopy(_value["d09"])})
