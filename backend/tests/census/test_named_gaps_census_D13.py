"""Named gaps pin every missing site exactly; they never satisfy completion."""
import json
from pathlib import Path

import pytest

from tests.census.build_read_sites_census_D13 import identifier
from tests.census.links_census_D13 import gate_sites, source_reads
from tests.census.read_sites_census_D13 import READ_PROOFS

pytestmark = pytest.mark.area_api_contract


def test_named_gaps_pin_every_unproved_reader_and_unresolved_expression_exactly():
    named = json.loads(Path(__file__).with_name('named_gaps_census_D13.json').read_text(encoding='utf-8'))
    sites = {(p, f, line, key) for (_, key), rows in gate_sites().items() for p, f, line in rows}
    missing = {site for site in sites if (site[0], site[1], site[3]) not in READ_PROOFS}
    assert {tuple(row['site']) for row in named['readers']} == missing
    assert {tuple(row['site']) for row in named['expressions']} == set(source_reads()[1])
    from tests.census.expression_reasons_census_D13 import EXPRESSION_REASONS
    assert set(EXPRESSION_REASONS) == set(source_reads()[1])
    assert {tuple(row['site']): row['missing_fact'] for row in named['expressions']} == EXPRESSION_REASONS
    for group, prefix in (('readers', 'D13-READ'), ('expressions', 'D13-EXPR')):
        rows = named[group]
        assert len({row['id'] for row in rows}) == len(rows)
        for row in rows:
            assert row['id'] == identifier(prefix, row['site'])
            assert len(row['missing_fact']) > 60
            assert row['reader_signature']


def test_generation_never_credits_an_unclassified_gap_or_generic_home_probe():
    from tests.census.reader_families_census_D13 import generated_proofs
    generated = generated_proofs()
    assert generated
    assert all(citation.startswith('tests/census/test_connections_census_D13_') for citation in generated.values())
    assert all('_gates.py::' not in citation for citation in generated.values())


def test_round3_source_moves_remain_explicit_and_never_discharge_a_reader():
    from tests.census.relocations_census_D13 import ROUND4_RELOCATIONS
    inventory = json.loads(Path(__file__).with_name('discovery_gaps_census_D13.json').read_text(encoding='utf-8'))
    assert [(tuple(old), tuple(new)) for old, new in inventory['relocated_read_sites']] == list(ROUND4_RELOCATIONS)
    sites = {(p, f, line, key) for (_, key), rows in gate_sites().items() for p, f, line in rows}
    for old, new in ROUND4_RELOCATIONS:
        assert old not in sites and new in sites
        if (new[0], new[1], new[3]) not in READ_PROOFS:
            assert list(new) in inventory['unproved_read_sites']
