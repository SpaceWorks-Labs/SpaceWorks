"""aud-security-3 PS-F2: one address block cannot fill the display registry (cache only, no database)."""
from unittest import mock

import pytest

from apps.presence import display_pairing


@pytest.fixture
def counts():
    seen = {}

    def bump(key, _window):
        seen[key] = seen.get(key, 0) + 1
        return seen[key]
    with mock.patch.object(display_pairing, "_bump", bump):
        yield seen


def _charge(address):
    return display_pairing._charge_network(display_pairing.network_of(address))


@pytest.mark.parametrize("pattern", ["2001:db8:1:{:x}::10", "198.51.100.{}"])
def test_many_small_networks_in_one_block_share_one_budget(counts, pattern):
    allowed = [_charge(pattern.format(n)) for n in range(1, display_pairing.MAX_UNCLAIMED_PER_BLOCK + 6)]
    assert allowed == [True] * display_pairing.MAX_UNCLAIMED_PER_BLOCK + [False] * 5


def test_another_block_is_unaffected_and_an_unknown_address_is_its_own_block(counts):
    for n in range(1, display_pairing.MAX_UNCLAIMED_PER_BLOCK + 6):
        _charge(f"2001:db8:1:{n:x}::10")
    assert _charge("2001:db8:2:1::10") is True
    assert _charge("203.0.113.5") is True
    assert display_pairing.block_of("unknown") == "unknown"
