"""D01 creator-join census (CX9 C4, decision 587): every quota key x every creator that writes its rows.

D01's gate tests prove each of the 81 registered keys at zero / last slot / next slot on the shared
helpers. This census proves the JOIN: every function under backend/apps that calls a quota admission
helper (an admission site) and every creator root that reaches it (HTTP view, admin action, worker,
command, import/restore), enumerated from source with drift guards, and for each site the passing
tests OBSERVED driving it to a refusal and to an admission (``spy_creator_joins_census_D01``; the
refusal tests assert the exact typed code and no rows/audit themselves). A key with no static site
must be enforced through a named seam with its cited proof. A site no test drives to a refusal yet is
listed in ``gaps`` with a reason and reported, never treated as proven.
"""
import ast
from pathlib import Path

import pytest

from apps.makerspaces.limits_core import KNOWN_LIMIT_KEYS
from tests.census.cited_proofs_cx9_recon import source_of
from tests.census.creator_joins_map_census_D01 import SEAM_KEYS, citation_of, load
from tests.census.creator_sites_census_D01 import roots, sites, transport_of
from tests.census.build_creator_joins_map_census_D01 import PHASES, join_id
from tests.census.open_ratchet_D07 import assert_ratchet

pytestmark = [pytest.mark.area_api_contract, pytest.mark.area_platform]
APPS = Path(__file__).resolve().parents[2] / "apps"
D01_PINS = Path(__file__).with_name("open_gaps_census_D01.json")


def _exists(site):
    path, qual = site.split("::")
    tree = ast.parse((APPS / path).read_text(encoding="utf-8"))
    names = set()

    def visit(node, stack):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(".".join(stack + [child.name]))
                visit(child, stack + [child.name])
    visit(tree, [])
    return qual in names


def test_admission_sites_match_the_pinned_map(record_property):
    data = load()
    live = sites()
    assert set(live) == set(data["sites"]), {"new": sorted(set(live) - set(data["sites"])),
                                             "gone": sorted(set(data["sites"]) - set(live))}
    assert {site: tuple(row["keys"]) for site, row in data["sites"].items()} == live
    record_property("D01_creator_join_sites", len(live))


def test_creator_roots_match_the_pinned_map(record_property):
    data = load()
    changed = {site: sorted(set(roots(site)) ^ set(row["roots"])) for site, row in data["sites"].items()
               if set(roots(site)) != set(row["roots"])}
    assert changed == {}, "A creator was added/removed for an admission site: review its quota proof"
    edges = [root for row in data["sites"].values() for root in row["roots"]]
    record_property("D01_creator_join_edges", len(edges))
    for transport in sorted({transport_of(root) for root in edges}):
        record_property("D01_creator_join_" + transport, sum(transport_of(root) == transport for root in edges))


def test_event_print_limit_is_reached_by_desk_station_and_event_bulk_jobs():
    # jobs.enqueue also queues wallet, member, staff and programme jobs. Its
    # quota branch requires both an event subject and a bulk print kind.
    assert set(roots("events/badge_prints.py::check_print_start")) == {
        "events.id_cards_views::EventCardJobView.post",
        "events.views_badge_prints::EventBadgeDeskView.get",
        "events.views_badge_prints::EventBadgeDeskView.post",
        "events.views_station_badges::EventStationBadgeView.get",
    }


def test_container_serializer_quota_is_observed_through_the_mounted_update_hook():
    assert roots("boxes/serializers.py::BoxSerializer.update") == (
        "operations.views_containers::ContainerDetailView.perform_update",
    )


def test_every_key_creator_transport_join_has_its_own_proofs_or_gap():
    data = load()
    assert data["version"] == 2, "Legacy site-only observations cannot certify creator joins"
    expected = {join_id(site, key, root, transport_of(root))
                for site, row in data["sites"].items() for key in row["keys"] for root in row["roots"]}
    assert set(data["joins"]) == expected
    proven = {identity for identity, row in data["joins"].items() if all(row[phase] for phase in PHASES)}
    assert proven.isdisjoint(data["gaps"]), "a proven site must leave the gap list"
    assert proven | set(data["gaps"]) == expected
    assert all(reason.strip() for reason in data["gaps"].values())


def test_every_cited_observation_is_a_live_test_that_asserts_a_refusal():
    for row in load()["joins"].values():
        for phase in PHASES:
            for proof in row[phase]:
                assert proof["run"] and proof["log"]
                source_of(citation_of(proof["nodeid"]))


def test_creator_join_completion_has_no_unproved_tuples():
    data = load()
    # C4 remains OPEN (decision 1254(b)): explained gaps are inventory, not certification. They are a pinned ratchet:
    # a new gap fails, and so does one that is now proven.
    assert_ratchet("creator_join_gaps", data["gaps"], D01_PINS)
    assert data["observed_outside_sites"] == [], "Review unclassified actual creator paths"


def test_every_known_limit_key_is_enforced_by_a_site_or_a_named_seam():
    data = load()
    static = {key for row in data["sites"].values() for key in row["keys"]}
    unproven_keys = {row["key"] for identity, row in data["joins"].items() if identity in data["gaps"]}
    seams = {key for key in KNOWN_LIMIT_KEYS if key not in static}
    assert seams == set(SEAM_KEYS), sorted(seams ^ set(SEAM_KEYS))
    for key, (seam_sites, proofs) in SEAM_KEYS.items():
        assert all(site in data["sites"] or _exists(site) for site in seam_sites), key
        for proof in proofs:
            source_of(proof)
    unproven = sorted(key for key in static if key in unproven_keys and not key.startswith("<"))
    assert set(unproven) == set(data.get("unproven_keys", [])), unproven
