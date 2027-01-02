"""D13 connections census: drift guards and the ledger-cell map (CX9 C3, decision 587).

The behaviour runs in three siblings:
  test_connections_census_D13_gates.py    - every cross-app switch read, both directions + restore
  test_connections_census_D13_declared.py - every registry dependency and cross-module capability requirement
  test_connections_census_D13_edges.py    - targeted edges that had no proof anywhere

This file refuses completion until the enumeration AND actual-reader proofs are complete:
  1. the link table equals the links discovered live from the registries and source (a new link fails here);
  2. every gate read site, including readers with home modules, needs its own traced proof;
  3. each of the 42 open C3 ledger cells maps every edge the ledger named to at least one proof, and every
     proof resolves: a cited test function exists, a LINK/CAP/REQ names a link in the table, a NOLINK is
     checked against the discovered links (so a future switch read turns it red), an NA carries a reason.
"""
import ast
import json
from functools import lru_cache
from pathlib import Path

import pytest

from apps.makerspaces.module_registry import BY_KEY
from tests.census.area_edges_census_D13_a import CELLS_A
from tests.census.area_edges_census_D13_b import CELLS_B
from tests.census.area_edges_census_D13_c import CELLS_C
from tests.census.link_table_census_D13 import GATE_PROOFS, TABLE_LINKS
from tests.census.links_census_D13 import APPS, BACKEND, all_links, gate_links, home_modules, gate_sites, source_reads
from tests.census.read_sites_census_D13 import READ_PROOFS

pytestmark = [pytest.mark.area_api_contract]
ROOT = BACKEND.parent
CELLS = {**CELLS_A, **CELLS_B, **CELLS_C}
from tests.census.cells_round6_census_D13 import R6_EDGES  # noqa: E402

for _cell, _edges in R6_EDGES.items():
    CELLS[_cell] = (CELLS[_cell][0], {**CELLS[_cell][1], **_edges})
from tests.census.cells_round7_census_D13 import R7_EDGES  # noqa: E402

for _cell, _edges in R7_EDGES.items():
    CELLS[_cell] = (CELLS[_cell][0], {**CELLS[_cell][1], **_edges})
# CX9-RECONCILIATION.md ledger rows with Cond C3 and Status open (42), by ledger id.
C3_OPEN_CELLS = {
    3: "asset_units", 9: "bulk_import", 15: "containers", 20: "evidence_uploads", 26: "guest_handover",
    33: "inventory", 40: "lending", 64: "request_workflow", 76: "staff_admin", 83: "stock_transfers",
    89: "stocktake", 95: "bookings", 102: "devices", 108: "machine_service", 115: "machines", 140: "auth",
    146: "member_accounts", 152: "membership", 159: "mobile", 165: "organizations", 176: "tenancy",
    182: "payments", 189: "payments_ledger", 196: "shop", 203: "analytics", 208: "api_contract", 212: "audit",
    217: "backup", 222: "data_export", 228: "discord", 234: "email", 240: "frontend_shell", 247: "mattermost",
    253: "notifications", 259: "platform", 266: "reports", 272: "slack", 278: "sms", 284: "telegram",
    289: "tenant_migration", 295: "webhook", 301: "whatsapp",
}
PREFIXES = {"LINK:": "gate", "CAP:": "capability", "REQ:": "requires"}


def _id(link):
    return f"{link[0]}:{link[1]}>{link[2]}"


def test_link_table_is_exactly_the_discovered_link_set():
    discovered = {_id(link) for link in all_links()}
    table = {_id(link) for link in TABLE_LINKS}
    assert sorted(discovered - table) == [], "new behaviour links without a D13 case: add them to the link table"
    assert sorted(table - discovered) == [], "links in the table that the source no longer has: remove them"


def test_every_switchless_gate_link_names_a_proof_for_its_reading_side():
    switchless = {f"{app}>{upstream}" for _, app, upstream in gate_links() if not home_modules(app)}
    assert sorted(set(GATE_PROOFS) - switchless) == []
    for link, proofs in GATE_PROOFS.items():
        assert proofs, link
        for proof in proofs:
            _check(proof, link)


def test_every_actual_gate_read_site_has_a_downstream_behaviour_proof():
    required = {(path, function, line, upstream) for (_, upstream), sites in gate_sites().items()
                for path, function, line in sites}
    proven = {site for site in required if (site[0], site[1], site[3]) in READ_PROOFS}
    missing = sorted(required - proven)
    assert missing == [], ("D13 actual-reader proof gaps (generic home probes earn no credit)", missing)
    readers = {(path, function, upstream) for path, function, _, upstream in required}
    assert sorted(set(READ_PROOFS) - readers) == [], "stale actual-reader proof bindings"
    for site, citation in READ_PROOFS.items():
        _check(citation, site)


def test_dynamic_gate_reads_must_be_resolved_before_connections_can_close():
    assert source_reads()[1] == (), ("D13 unresolved dynamic readers; enumerate their keys", source_reads()[1])


def test_read_site_inventory_is_exact_in_both_directions():
    inventory = json.loads(Path(__file__).with_name("discovery_gaps_census_D13.json").read_text(encoding="utf-8"))
    live = {(path, function, line, upstream) for (_, upstream), sites in gate_sites().items()
            for path, function, line in sites}
    assert live == {tuple(row) for row in inventory["read_sites"]}, "A read site changed: review its actual-reader proof"
    assert set(source_reads()[1]) == {tuple(row) for row in inventory["unresolved"]}


@lru_cache(maxsize=None)
def _functions(path):
    tree = ast.parse((BACKEND / path).read_text(encoding="utf-8"))
    names = {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            names |= {f"{node.name}::{item.name}" for item in node.body
                      if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))}
    return names


def _check(proof, where):
    if proof.startswith("NA:"):
        assert len(proof) > 40, (where, "an N/A needs a written reason", proof)
        return
    for prefix, kind in PREFIXES.items():
        if proof.startswith(prefix):
            down, up = proof[len(prefix):].split(">", 1)
            assert (kind, down, up) in TABLE_LINKS, (where, proof, "names no link in the D13 table")
            return
    if proof.startswith("NOLINK:"):
        app, module = proof[len("NOLINK:"):].split(">", 1)
        assert (APPS / app).is_dir() and module in BY_KEY, (where, proof, "names no real app/module")
        unknown = [read for read in source_reads()[1] if read[0].split("/")[1] == app]
        assert unknown == [], (where, proof, "NOLINK cannot certify unresolved readers", unknown)
        assert ("gate", app, module) not in gate_links(), (where, proof, "the app now reads that switch")
        return
    path, name = proof.split("::", 1)
    if path.startswith("frontend/"):
        source = ROOT / path
        assert source.is_file(), (where, proof)
        assert name in source.read_text(encoding="utf-8"), (where, proof, "test title not found")
        return
    assert path.startswith("tests/") and (BACKEND / path).is_file(), (where, proof, "no such test file")
    assert name in _functions(path), (where, proof, "no such test function")


def test_every_open_c3_ledger_cell_is_mapped_to_proofs_for_each_named_edge():
    assert {cell: area for cell, (area, _) in CELLS.items()} == C3_OPEN_CELLS
    for cell, (area, edges) in sorted(CELLS.items()):
        assert edges, (cell, area)
        behavioural = 0
        for edge, proofs in edges.items():
            assert proofs, (cell, area, edge, "an edge without a proof")
            for proof in proofs:
                _check(proof, f"cell {cell} {area}: {edge}")
            behavioural += any(proof.startswith(("tests/", "frontend/")) for proof in proofs)
        assert behavioural == len(edges), (cell, area, "every edge needs a behavioural test; LINK/NOLINK alone earns no credit")


@pytest.mark.parametrize("kind", ["requires", "capability", "gate"])
def test_each_link_kind_is_non_empty_and_names_registered_keys(kind):
    links = [link for link in TABLE_LINKS if link[0] == kind]
    assert links, kind
    for _, down, up in links:
        upstream = up.split(":", 1)[1] if up.startswith("feature:") else up
        assert upstream, (kind, down, up)
        if kind != "gate":
            assert "." in down or down in BY_KEY, (kind, down)


def test_census_files_stay_under_the_file_ceiling():
    for path in sorted(Path(__file__).parent.glob("*_D13*.py")):
        assert len(path.read_text(encoding="utf-8").splitlines()) <= 300, path.name
