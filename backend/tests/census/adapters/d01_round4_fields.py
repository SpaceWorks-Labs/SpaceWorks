"""D01 round 4: list, switch and relation fields that arrived after round 3 (same contract as d01_domain_fields)."""
from rest_framework import serializers as s

from tests.census.adapters.d01_domain_fields import Domain, relation_cases


def _boundary(*args, **kwargs):
    from tests.census.boundaries_census_D01 import Boundary
    return Boundary(*args, **kwargs)


def _seat_cases(field, world):
    return (_boundary("seats:none_of_them", []), _boundary("seats:one", [1]),
            _boundary("seats:not_a_list", {"1": 1}, "not_a_list"))


def _said_only_cases(field, world):
    return (_boundary("said:false", False), _boundary("said:true", True),
            _boundary("bool:below", -1, "invalid"), _boundary("bool:above", 2, "invalid"))


def _concealed_relation_cases(field, world):
    # An unknown space answers 404 through the parent, so only the readable cases belong to the field.
    return tuple(case for case in relation_cases(field, world) if case.label != "relation:missing")


def round4_registry():
    from apps.accounts.concealed_fields import ConcealedPrimaryKeyRelatedField
    from apps.admin_api.api_client_serializers_clients import _ServableMakerspaceField
    from apps.payments.serializers_reconciliation import SeatIdsField
    from apps.presence.serializers import SaidOnlyBooleanField

    concealed = ("apps.accounts.concealed_fields:ConcealedPrimaryKeyRelatedField.to_internal_value", "3f6710dde94b6270")
    return {
        SeatIdsField: Domain(
            s.ListField, "ListField of ids >= 1, max 500, null allowed; __init__ only fixes child and bound.",
            (("apps.payments.serializers_reconciliation:SeatIdsField.__init__", "ca1510330085327b"),),
            sized=lambda field, size, world: list(range(1, size + 1)), extra=_seat_cases),
        SaidOnlyBooleanField: Domain(
            s.BooleanField, "BooleanField that reads a missing form key as absent instead of False.",
            (("apps.presence.serializers:SaidOnlyBooleanField", "de677c771c2d594f"),),
            extra=_said_only_cases, finite=lambda field: True),
        _ServableMakerspaceField: Domain(
            None, "Primary key of a servable space; an unknown one is concealed as 404 by the shared field.",
            (("apps.admin_api.api_client_serializers_clients:_ServableMakerspaceField", "922784f8b9583329"),
             concealed),
            extra=_concealed_relation_cases, finite=lambda field: True),
        ConcealedPrimaryKeyRelatedField: Domain(
            None, "PrimaryKeyRelatedField whose unknown or foreign row is a 404, never a field error that tells it apart.",
            (concealed,), extra=_concealed_relation_cases, finite=lambda field: True),
    }
