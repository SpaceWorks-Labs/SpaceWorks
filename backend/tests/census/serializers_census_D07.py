"""Discover serializer relations, including FKs synthesized by ModelSerializer.

This produces obligations, never an authorization oracle. Import/constructor
failures remain named gaps; they cannot silently remove an input from the census.
"""
import importlib
from functools import lru_cache

from rest_framework import serializers

from tests.census.source_census_D07 import source_inventory


CONSTRUCTOR_EXEMPTIONS = {
    "apps.maintenance.repairs.serializers_issues._IssueStepSerializer":
        "Abstract masking base of response-only rows; IssueEventSerializer and TechnicianDispatchSerializer supply Meta.model.",
    "apps.machines.serializers_machine_types._CustomMachineTypeConfigSerializer":
        "Abstract ModelSerializer validation mixin; concrete create/update subclasses declare Meta.model.",
    "apps.operations.views_stocktake_discipline.StrictModelSerializer":
        "Abstract ModelSerializer input guard; PolicySerializer and ScheduleSerializer supply Meta.model.",
}
RECURSIVE_OUTPUT_EXEMPTIONS = {
    "apps.operations.views_area_overview.AreaGroupSerializer":
        "views_area_overview.AreaOverviewView.get uses AreaOverviewSerializer only as its response; children repeats the same output group schema.",
}


def serializer_name(cls):
    return cls.__module__ + "." + cls.__qualname__


@lru_cache(maxsize=1)
def serializer_types():
    modules = {path.removesuffix(".py").replace("/", ".").removesuffix(".__init__")
               for path, _line, _name in source_inventory()["serializer_classes"]}
    errors = []
    for name in sorted(modules):
        try:
            importlib.import_module(name)
        except Exception as exc:  # inventory the gap; the guard below fails it
            errors.append((name, type(exc).__name__, str(exc)))
    found, pending = set(), [serializers.BaseSerializer]
    while pending:
        parent = pending.pop()
        for cls in parent.__subclasses__():
            if cls in found:
                continue
            found.add(cls)
            pending.append(cls)
    return tuple(sorted((cls for cls in found if cls.__module__.startswith("apps.")),
                        key=serializer_name)), tuple(errors)


def writable_related_paths(serializer, prefix="", ancestors=frozenset()):
    cls = type(serializer)
    if cls in ancestors:
        if serializer_name(cls) in RECURSIVE_OUTPUT_EXEMPTIONS:
            return  # Inspect all first-visit fields; only the repeated output edge ends.
        raise ValueError("Recursive serializer needs an explicit bounded input adapter: " + serializer_name(cls))
    ancestors = ancestors | {cls}
    for name, field in serializer.fields.items():
        if field.read_only:
            continue
        path = prefix + name
        if isinstance(field, serializers.ManyRelatedField):
            yield path + "[]"
        elif isinstance(field, serializers.RelatedField):
            yield path
        elif isinstance(field, serializers.ListSerializer):
            yield from writable_related_paths(field.child, path + "[].", ancestors)
        elif isinstance(field, serializers.BaseSerializer):
            yield from writable_related_paths(field, path + ".", ancestors)


@lru_cache(maxsize=1)
def runtime_relations():
    classes, import_errors = serializer_types()
    found, errors = set(), list(import_errors)
    assert set(CONSTRUCTOR_EXEMPTIONS) <= {serializer_name(cls) for cls in classes}, "Stale serializer-base exemption"
    assert set(RECURSIVE_OUTPUT_EXEMPTIONS) <= {serializer_name(cls) for cls in classes}, "Stale recursive-output exemption"
    for cls in classes:
        try:
            if serializer_name(cls) in CONSTRUCTOR_EXEMPTIONS:
                assert not hasattr(getattr(cls, "Meta", None), "model"), "Abstract exemption became concrete"
                continue
            if issubclass(cls, serializers.ListSerializer):
                children = [child for child in classes
                            if getattr(getattr(child, "Meta", None), "list_serializer_class", None) is cls]
                assert children, "List serializer needs an explicitly declared concrete child"
                for child in children:
                    instance = child(many=True).child
                    found.update((serializer_name(child), path) for path in writable_related_paths(instance))
                continue
            instance = cls()
            found.update((serializer_name(cls), path) for path in writable_related_paths(instance))
        except Exception as exc:
            errors.append((serializer_name(cls), type(exc).__name__, str(exc)))
    return frozenset(found), tuple(errors)


def bound_runtime_relations():
    from tests.census.test_related_census_D07 import relation_cases, write_serializer_class

    found = set()
    for op, name in relation_cases():
        found.add((serializer_name(write_serializer_class(op)), name))
    from tests.census.inv_pins_D07 import relation_pairs  # D07 inventory programme: pinned response-only relations
    from tests.census.inv_lanes_D07 import merged_set  # D07 inventory lanes: shard-only registration
    return found | relation_pairs() | merged_set("RUNTIME_RELATIONS")
