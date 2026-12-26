"""The loader over keys asks the mapping, so keys that are unwrapped on demand are found. No database."""
import pytest

from apps.encryption.crypto import PiiKeyUnavailable
from apps.encryption.look_alikes import keys_loader


class OnDemand(dict):
    def __missing__(self, version):
        return f"key-{version}"


def test_a_mapping_that_unwraps_on_demand_is_asked():
    assert keys_loader(OnDemand())(3) == "key-3"


def test_a_version_that_is_not_there_is_an_unavailable_key():
    assert keys_loader({1: "a"})(1) == "a"
    with pytest.raises(PiiKeyUnavailable):
        keys_loader({1: "a"})(2)
