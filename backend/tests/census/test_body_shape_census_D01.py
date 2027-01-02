"""D01, without a database: a body that is no JSON object is a typed refusal on every live write, never a crash.

A serializer that refuses the whole body with plain text at the top level breaks DRF's own error object, and the
caller gets a 500 (apps/core/closed_input.py). Each serializer of each mounted write runs here with such bodies;
tests/flows/test_body_shape_views.py sends them to real routes.
"""
import pytest
from rest_framework import serializers as s
from rest_framework.exceptions import APIException

from apps.hardware_requests.replay_failures import ReplayFailure
from apps.payments.models import MakerspacePaymentSettings
from tests.census.adapters.d01_classification import classify
from tests.census.input_inventory_census_D09 import instantiate, operations

BODIES = (None, [1], ["x"], [{"a": 1}], [], "x", 5, {"census_unknown_key": True})
# The route always hands this one its stored row.
INSTANCES = {"MakerspacePaymentSettingsSerializer": MakerspacePaymentSettings}


def requests():
    found = {}
    for operation in operations():
        for _name, variant in classify(operation).variants:
            root = instantiate(variant)
            if not isinstance(root, s.ListSerializer):  # there a list is the right body and its errors are a list too
                found.setdefault((type(root).__module__, type(root).__qualname__), (operation.key, variant))
    return [pytest.param(variant, id=f"{name[1]}-{key.partition('[')[2].partition(';')[0]}")
            for name, (key, variant) in sorted(found.items(), key=lambda item: item[0])]


@pytest.mark.parametrize("variant", requests())
def test_a_body_that_is_no_object_is_refused_with_named_errors(variant):
    for body in BODIES:
        root = instantiate(variant, data=body)
        if type(root).__name__ in INSTANCES:
            root.instance = INSTANCES[type(root).__name__]()
        try:
            valid = root.is_valid()
        except APIException as refused:
            assert 400 <= refused.status_code < 500, (body, refused.status_code)
            continue
        except ReplayFailure:
            continue  # the replay routes answer it as their own typed refusal
        assert isinstance(root.errors, dict) and (valid or root.errors), (body, valid)
        assert not valid or isinstance(body, dict), (body, "was taken as an object")
