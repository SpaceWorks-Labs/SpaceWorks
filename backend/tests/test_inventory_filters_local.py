"""The inventory list and export filters take the words the console sends."""
import pytest
from rest_framework.exceptions import ValidationError

from apps.admin_api.inventory_filters import apply_inventory_list_filters
from apps.inventory.models import InventoryProduct


def _sql(**params):
    return str(apply_inventory_list_filters(InventoryProduct.objects.all(), params).query)


def test_archived_all_means_both_like_an_omitted_value():
    assert _sql(archived="all") == _sql() == _sql(archived="")
    assert _sql(archived="true") != _sql()


@pytest.mark.parametrize("params", [{"archived": "invented"}, {"low_stock": "all"}, {"out_of_stock": "all"}])
def test_other_words_are_still_refused(params):
    with pytest.raises(ValidationError):
        _sql(**params)
