"""Omit one optional field while preserving required peers and decoder context."""
import uuid
from copy import deepcopy

from rest_framework import serializers

from tests.census.input_inventory_census_D09 import instantiate
from tests.census.inventory_census_D01 import value_at
from tests.census.oracles_census_D01 import normalized_sample, null_contract


def remove(body, path):
    result = deepcopy(body)
    parent = value_at(result, path[:-1])
    assert isinstance(parent, dict), (path, "omission requires a named input field")
    parent.pop(path[-1], None)
    return result


def assert_omission(variant, path, adapter, output_path, world=None):
    assert adapter is not None, (path, "optional omission needs complete validated peers")
    options = {"context": adapter.context, "instance": adapter.instance, "partial": False}
    from tests.census.adapters.d01_ancestors import complete_peers
    # A nested optional key (kit_components.0.note) needs its parent entry present to be omitted from.
    full = complete_peers(instantiate(variant, context=adapter.context, instance=adapter.instance),
                          path, adapter.body, world)
    from tests.census.adapters.d01_peer_overrides import settle_peers
    full = settle_peers(instantiate(variant, context=adapter.context, instance=adapter.instance), path, full)
    from tests.census.adapters.d01_peer_overrides import blank_unapproved
    full = blank_unapproved(instantiate(variant, context=adapter.context, instance=adapter.instance), path, full)
    body = remove(full, path)
    baseline = instantiate(variant, data=deepcopy(full), **options)
    expected = remove(baseline.to_internal_value(deepcopy(full)), output_path)
    root = instantiate(variant, data=body, **options)
    from tests.census.inventory_census_D01 import writable_fields
    field = dict(writable_fields(root))[path]
    assert not field.required
    if field.default is not serializers.empty:
        if field.default is uuid.uuid4:
            # A fresh identifier per decode: prove it is a canonical v4 and differs between omissions, then compare the rest.
            first = value_at(root.to_internal_value(body), output_path[:-1])[output_path[-1]]
            again = value_at(instantiate(variant, data=deepcopy(body), **options).to_internal_value(deepcopy(body)),
                             output_path[:-1])[output_path[-1]]
            parsed = uuid.UUID(str(first))
            assert parsed.version == 4 and str(parsed) == str(first) and str(first) != str(again), (path, first, again)
            value_at(expected, output_path[:-1])[output_path[-1]] = first
            return _compare_with_uuid(root, body, expected, output_path, first, path)
        assert not callable(field.default) or field.default in {dict, list, str, set, tuple}, (
            path, "time/context-dependent default needs an independent fixture")
        default = field.get_default()
        value_at(expected, output_path[:-1])[output_path[-1]] = (
            null_contract(root, path) if default is None else normalized_sample(field, default))
    # This command explicitly inserts reason='' even when omitted (decision 576;
    # bookings/services_decisions.py::BookingDecisionSerializer.to_internal_value).
    from apps.bookings.services_decisions import BookingDecisionSerializer
    if type(root) is BookingDecisionSerializer and path == ("reason",):
        expected["reason"] = ""
    from apps.admin_api.serializers_membership_plans import MembershipTermCancelSerializer
    if type(root) is MembershipTermCancelSerializer and path == ("credit_review", "currency"):
        expected["credit_review"]["currency"] = ""
    assert root.to_internal_value(body) == expected, (path, "omission changed peers/defaults")


def _compare_with_uuid(root, body, expected, output_path, first, path):
    """The generated key differs per decode, so the second decode is compared with that key swapped in."""
    actual = root.to_internal_value(body)
    value_at(actual, output_path[:-1])[output_path[-1]] = first
    assert actual == expected, (path, "omission changed peers/defaults")
