"""Canonical direct lookup/instance bindings for bodyless deletes and updates."""
import ast

from django.db import models
from django.shortcuts import get_object_or_404
from rest_framework.generics import get_object_or_404 as drf_get_object_or_404

from tests.census.adapters.d07_models import model_reference
from tests.census.generated_source_census_D11 import (
    SourceGap, assignment_name, keyword, sites, unconditional,
)

LOOKUPS = {get_object_or_404, drf_get_object_or_404}


def lookup_model(calls):
    candidates = {model_reference(site.node.args[0], local, {}) for site, ref, local in calls
                  if ref in LOOKUPS and site.node.args}
    candidates.discard(None)
    if len(candidates) != 1:
        raise SourceGap("Bodyless deletion needs exactly one source-resolved get_object_or_404 model")
    return candidates.pop()


def lookup_binding(model, calls, boundary, target):
    """Prove the absent-pk refusal reaches Django's canonical 404 lookup first."""
    matches = [(site, local) for site, ref, local in calls if ref in LOOKUPS
               and site.function is boundary.function]
    if len(matches) != 1:
        boundary.missing("direct target needs one same-handler canonical get_object_or_404 lookup")
    site, local = matches[0]
    if not (unconditional(site) and site.node.lineno < boundary.node.lineno
            and assignment_name(site) == target and len(site.node.args) == 1
            and {item.arg for item in site.node.keywords} == {"pk"}
            and ast.unparse(keyword(site, "pk")) in {"pk", "self.kwargs['pk']", 'self.kwargs["pk"]'}
            and model_reference(site.node.args[0], local, {}) is model):
        site.missing("direct target needs its exact model, audited name and untransformed pk lookup")
    if model._default_manager._queryset_class.get is not models.QuerySet.get:
        site.missing("custom QuerySet.get needs its lookup/effect/refusal projection")
    rebound = [item for item in sites(site.function) if isinstance(item.node, ast.Assign)
               and site.node.lineno < item.node.lineno < boundary.node.lineno
               and any(isinstance(left, ast.Name) and left.id == target for left in item.node.targets)]
    if rebound:
        rebound[0].missing("direct lookup target is rebound before its consumer")
    return site


def update_binding(constructor, calls, model, target):
    """ModelSerializer.save mutates the supplied instance even without assignment."""
    instance = keyword(constructor, "instance")
    if constructor.node.args:
        if len(constructor.node.args) != 1 or instance is not None:
            constructor.missing("direct update needs exactly one instance binding")
        instance = constructor.node.args[0]
    if not isinstance(instance, ast.Name) or instance.id != target:
        constructor.missing("direct update serializer must bind the exact audited instance")
    return lookup_binding(model, calls, constructor, target)
