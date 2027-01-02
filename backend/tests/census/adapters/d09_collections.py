"""Bounded witnesses for declared DRF collections; full validators still decide.

A typed DictField admits arbitrary string keys. Custom dictionary decoders and
domain-specific key vocabularies still need their own declaration or facts.
"""
from copy import deepcopy

from rest_framework import serializers as s

from tests.census.adapters.d09_documents import LIMIT
from tests.census.adapters.d09_peers import finite_product
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter


def list_values(field, children, path):
    minimum = getattr(field, "min_length", None) or 0
    maximum = getattr(field, "max_length", None)
    empty = minimum == 0 and getattr(field, "allow_empty", True)
    count = max(minimum, 1)
    if maximum == 0:
        if empty:
            return [[]]
        raise UnsupportedAdapter(f"{path}: contradictory collection bounds")
    if count > 16 or maximum is not None and count > maximum:
        raise UnsupportedAdapter(f"{path}: collection size {count} needs a bounded domain fixture")
    result = [[]] if empty else []
    # Independent declared choices allow distinct children and ordered pairs.
    # Repeating one child cannot satisfy uniqueness/cross-child validators.
    for values in finite_product([children] * count):
        # Copy each child: deepcopy of the list would keep one shared child aliased across positions.
        result.append([deepcopy(value) for value in values])
        if len(result) == LIMIT:
            break
    return result


def dictionary_values(field, children, path):
    if type(field) is not s.DictField:
        raise UnsupportedAdapter(f"{path}: custom dictionary requires its declared key vocabulary")
    result = [{}] if field.allow_empty else []
    for value in children:
        result.append({"d09": deepcopy(value)})
        if len(result) == LIMIT:
            break
    return result
