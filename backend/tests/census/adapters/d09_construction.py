"""D09's opt-in extension of the shared sampler: documents and finite peers.

No monkeypatch of the shared factory; other censuses keep their current sampler.
Only declaration-derived candidates are tried, with complete validation each time.
Opaque JSON, domain state, signatures and unresolved polymorphism stay gaps.
"""
from copy import deepcopy
import inspect

from rest_framework import serializers as s
from rest_framework.exceptions import APIException, ValidationError

from tests.census.adapters.d07_inputs import (
    instantiate_input, sample, validated as shared_validated,
)
from tests.census.adapters.d07_semantics import input_values
from tests.census.adapters.d09_documents import candidates, declaration
from tests.census.adapters.d09_peers import finite_product, peer_attempts
from tests.census.adapters.d09_collections import dictionary_values, list_values
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter


def field_candidates(field, world, path):
    if isinstance(field, s.ListSerializer):
        if field.max_length == 0:
            return list_values(field, [], path)
        return list_values(field, bodies(field.child, world, path=path + "[]"), path)
    if isinstance(field, s.Serializer):
        return bodies(field, world, path=path)
    if isinstance(field, s.BooleanField):
        return [False, True]
    declared = declaration(field)
    if declared is not None and isinstance(field, s.JSONField):
        from tests.census.adapters.d09_pack import pack_configuration_values
        exported = pack_configuration_values(field, world, path)
        if exported is not None:
            return [value for value in exported if field.run_validation(deepcopy(value)) is not None]
        wrapped = None
        if isinstance(declared, dict):
            options = candidates(declared, path)
        elif isinstance(declared, s.BaseSerializer) or (
                isinstance(declared, type) and issubclass(declared, s.BaseSerializer)):
            wrapped = declared
            options = bodies(instantiate_input(wrapped, context=field.context), world, path=path)
        else:
            raise UnsupportedAdapter(f"{path}: JSON annotation lacks a concrete grammar/serializer")
        values = []
        for value in options:
            try:
                if wrapped is not None:
                    checked = instantiate_input(wrapped, data=deepcopy(value), context=field.context, partial=False)
                    checked.is_valid(raise_exception=True)
                field.run_validation(deepcopy(value))
            except APIException:
                continue
            values.append(value)
        if not values:
            raise UnsupportedAdapter(f"{path}: JSON grammar witnesses rejected by the actual field")
        return values
    if isinstance(field, s.ChoiceField) and not isinstance(field, s.MultipleChoiceField):
        return [value for value in field.choices if value not in ("", None)]
    if isinstance(field, s.MultipleChoiceField):
        return [[value] for value in field.choices if value not in ("", None)]
    if isinstance(field, s.ListField):
        if field.max_length == 0:
            return list_values(field, [], path)
        return list_values(field, field_candidates(field.child, world, path + "[]"), path)
    if isinstance(field, s.DictField):
        return dictionary_values(field, field_candidates(field.child, world, path + ".*"), path)
    # Some DTOs declare CharField but close its vocabulary in validate_<name>.
    # Reuse D07's ACCEPT-polarity source analysis, never values from a refusal
    # response or a comparison whose only branch rejects that value.
    parent = field.parent
    handler = getattr(parent, "validate_" + str(field.field_name), None)
    function = getattr(handler, "__func__", handler)
    if inspect.isfunction(function):
        parameters = [name for name in inspect.signature(function).parameters if name not in {"self", "cls"}]
        if len(parameters) == 1:
            from tests.census.adapters.d07_selectors import selector_vocabulary
            declared = selector_vocabulary(function, parameters[0], type(parent))
            values = []
            for group in declared:
                for value in group:
                    if value not in values:
                        values.append(value)
            if values:
                return values
    return [sample(field, world, path.rsplit(".", 1)[-1])]


def bodies(serializer, world, supplied=None, *, path="$", optional=False):
    if isinstance(serializer, s.ListSerializer):
        if supplied is not None:
            return [supplied]
        if serializer.max_length == 0:
            return list_values(serializer, [], path)
        return list_values(serializer, bodies(serializer.child, world, path=path + "[]", optional=optional), path)
    facts = {**input_values(serializer, world), **dict(supplied or {})}
    if facts.keys() - serializer.fields.keys():
        raise UnsupportedAdapter(f"{path}: supplied fields absent from the declared serializer")
    names, parts = [], []
    for name, field in serializer.fields.items():
        if field.read_only:
            if name in facts:
                raise UnsupportedAdapter(f"{path}.{name}: read-only supplied fact")
            continue
        if name in facts:
            names.append(name)
            parts.append([facts[name]])
        elif field.required or (optional and isinstance(field, s.CharField)
                                and not isinstance(field, s.ChoiceField)):
            names.append(name)
            parts.append(field_candidates(field, world, f"{path}.{name}"))
    return [dict(zip(names, values)) for values in finite_product(parts)]


def validated(schema, world, options, values, operation):
    if "event" in world.objects:
        from tests.census.adapters.d02_creation import creation_values
        from tests.census.adapters.d02_preparation import version_input
        root = instantiate_input(schema, **options)
        bindings = options["context"]["view"].kwargs
        facts = creation_values(operation, root, world, bindings)
        if "expected_version" in getattr(root, "fields", {}):
            facts.update(version_input(operation, world, bindings, root))
        values = {**facts, **dict(values or {})}
    # Preserve the successful shared path, including its reviewed semantic facts.
    # This fallback is construction only: it never picks a different mounted
    # polymorphic serializer or derives an HTTP oracle from a refusal response.
    try:
        return shared_validated(schema, world, options, values, operation)
    except (UnsupportedAdapter, ValidationError) as original:
        last = str(original)
    for optional in (False, True):
        root = instantiate_input(schema, **options)
        for body in bodies(root, world, values, optional=optional):
            validator = instantiate_input(schema, data=deepcopy(body), **options)
            try:
                validator.is_valid(raise_exception=True)
            except APIException as error:
                last = repr(error.detail)
                if isinstance(error, ValidationError):
                    extra = optional_peer(schema, world, options, body, error.get_codes())
                    if extra is not None:
                        return extra
                continue
            return body, validator
    raise UnsupportedAdapter(f"{operation.key}: document/finite-peer construction gap: {last}")


def optional_peer(schema, world, options, body, codes):
    """Up to three absent declared peers at the exact refusing object.

    Reuses D07's list/dict error-path interpretation. Existing facts are never
    altered, and a request-dependent polymorphic branch is never substituted.
    """
    from tests.census.adapters.d07_inputs import non_field_paths, walk_path

    paths = non_field_paths(codes)
    if paths is None or len(paths) != 1:
        return None
    path = paths.pop()
    root = instantiate_input(schema, **options)
    node, container = walk_path(root, body, path)
    if not isinstance(node, s.Serializer) or not isinstance(container, dict):
        return None
    choices = {}
    for name, field in node.fields.items():
        if field.read_only or name in container:
            continue
        try:
            choices[name] = field_candidates(field, world, name)
        except UnsupportedAdapter:
            continue
    for names, values in peer_attempts(choices):
        candidate = deepcopy(body)
        target = candidate
        for part in path:
            target = target[part]
        target.update(deepcopy(dict(zip(names, values))))
        validator = instantiate_input(schema, data=candidate, **options)
        if validator.is_valid():
            return candidate, validator
    return None
