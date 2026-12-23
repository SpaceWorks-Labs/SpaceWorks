"""backend-B17 (decisions 2025, 2208): every card holder kind tells account erasure how to find and blank a person."""
from apps.card_designs.holders import KINDS, erasures


def test_every_holder_kind_registers_account_erasure():
    assert set(erasures()) == set(KINDS), "a new holder kind must call register_erasure"
    for kind, erasure in erasures().items():
        assert callable(erasure.owned) and callable(erasure.redact), kind
