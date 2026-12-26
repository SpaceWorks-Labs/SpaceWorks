"""The round trip's row maker fills every link to an organization it is given (backend-B08 r4). No database."""
import random
from types import SimpleNamespace

from django.apps import apps

from tests.tenant_migration.made_up_rows import ORGANIZATION, _values


class _Made(dict):
    def get(self, label, default=None):
        return dict.get(self, label, SimpleNamespace(pk=1))


def test_a_given_organization_is_never_left_empty():
    model = apps.get_model("events.EventSponsor")
    made = _Made({ORGANIZATION: SimpleNamespace(pk=4)})
    assert {_values(model, made, random.Random(seed), {})["organization_id"] for seed in range(40)} == {4}
