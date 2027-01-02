"""Round 17 shard 04 (decisions 558(b), 760, 898): backup leftovers that read NO clock, each with a premise re-checked from the CURRENT source on every run.

A static premise (``clock_free``) is part of the proof: the function body (nested functions excluded) has no clock/date call, no date arithmetic attribute and no clock-named parameter
read, so there is no calendar boundary to probe; an edit that adds one turns the row red. What each function does instead (its real, comparable behaviour):

* ``object_ownership.ObjectOwnershipPlan.bind_component`` / ``verify_component``  closure of packaged objects by (bucket, key) identity and byte equality (size + sha256); the only
  ``expired`` token is the stored ``retention_state`` string
* ``object_reference_retention.evidence_projection``  carries the STORED ``object_expired_at`` verbatim; ``capture_at`` is accepted and never read, so the answer is the same at
  ``end-1us``, ``end``, ``end+1us`` (executed below)
* ``archive_objects._collect_evidence_objects``  copies the stored expiry as ``isoformat()`` into the manifest ownership; it never compares it to a clock
"""
import ast

from tests.census.adapters.d04_recordonly import CLOCK_PARAMS, CLOCK_READS, TEMPORAL_ATTRS, find_function, own_nodes
from tests.census.inventory_census_D04 import TIME_CALLS, dotted
from tests.census.round11_r17_world_census_D04 import probes
from tests.census.scenarios_census_D04 import key

_B = "backup."


def clock_free(path, tail):
    """Adapter: the function's own body is demonstrably free of any clock, calendar or window arithmetic."""
    def run(scenario, patch):
        function = find_function(path, tail)
        assert function is not None, (path, tail)
        for node in own_nodes(function):
            if isinstance(node, ast.Call):
                called = (dotted(node.func) or "").rsplit(".", 1)[-1]
                assert called not in TIME_CALLS and called not in CLOCK_READS, (path, tail, called)
            if isinstance(node, ast.Attribute):
                assert node.attr not in TEMPORAL_ATTRS, (path, tail, node.attr)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                assert node.id not in CLOCK_PARAMS, (path, tail, node.id)
    return run


def evidence_projection(scenario, patch):
    from apps.backup.object_reference_retention import evidence_projection as project
    end, clocks = probes(scenario)
    row = {"object_retention_state__status": "expired", "object_retention_state__object_expired_at": end,
           "object_retention_state__expired_size_bytes": 7}
    first = project(row, clocks[0])
    for capture_at in clocks[1:] + (end + 400 * (clocks[1] - clocks[0]),):
        assert project(row, capture_at) == first, (scenario.name, capture_at)
    assert first.object_expired_at == end and first.retention_state == "expired" and first.expired_size_bytes == 7
    live = project({}, clocks[0])
    assert live == project({}, clocks[2])


def _entry(module, tail, behaviour=None):
    path = "apps/backup/" + module + ".py"
    premise = clock_free(path, tail)
    if behaviour is None:
        return key("backup." + module, tail), premise

    def both(scenario, patch):
        premise(scenario, patch)
        behaviour(scenario, patch)
    return key("backup." + module, tail), both


CASES = dict((
    _entry("object_ownership", "ObjectOwnershipPlan.bind_component"),
    _entry("object_ownership", "ObjectOwnershipPlan.verify_component"),
    _entry("object_reference_retention", "evidence_projection", evidence_projection),
    _entry("archive_objects", "_collect_evidence_objects"),
))
