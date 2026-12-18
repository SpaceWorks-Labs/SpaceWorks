"""Citation relevance gate (decision 1195, CITE-AUDIT).

``test_edit_flow_coverage`` proves a cited node id EXISTS; this proves the cited test REFERENCES the route (by URL name,
path, view class, backing service function, command name or a pins file it reads). A citation that does not is a
"suspect": the cell it fills is counted as covered but nothing shows that. Allowlisted indirect citations live in
``citation_allowlist.json`` (each with a reason); per-module ratchet ceilings in ``citation_ratchet.json`` stop a
module that is not clean yet from growing; ``FLOW_GUARD_RELEASE=1`` requires zero suspects everywhere.
``CITE_REPORT=1`` or ``-vvv`` prints every suspect (module, route, cell, node, why).
"""
from __future__ import annotations

import json
import os

import pytest

from tests.flows import cite_core, cite_facts, guard_core


@pytest.fixture(scope="module")
def found():
    registry, owner, _dupes = guard_core.load_registry()
    return cite_core.suspects(registry, owner, cite_facts.surface_facts(), cite_core.load_allowlist())


def test_report_every_suspect_citation(found, capsys, request):
    registry = guard_core.load_registry()[0]
    table = cite_core.counts(found)
    with capsys.disabled():
        print("\nCITATION SUSPECTS (cited test never references its route)\n" + cite_core.format_counts(table))
        print("RELATIONS", dict(cite_core.relation_counts(registry, cite_facts.surface_facts())))
        if os.environ.get("CITE_REPORT") == "1" or request.config.getoption("verbose") >= 3:
            for module, key, cell, node, why in sorted(found, key=lambda r: (r[0], str(r[1]), r[2], r[3])):
                print(f"SUSPECT|{module}|{key[0]}|{key[1]}|{cell}|{node}|{why}")
            facts = cite_facts.surface_facts()
            for key in sorted({r[1] for r in found}, key=str):
                f = facts.get(key)
                if f is not None:
                    print(f"FACT|{key[0]}|{key[1]}|{f.kind}|{f.full_name}|{f.route}|{sorted(f.views)}|{sorted(f.idents)}")
    assert isinstance(table, dict)


def test_suspects_never_exceed_the_module_ceiling(found):
    ceilings = json.loads((cite_core.HERE / "citation_ratchet.json").read_text(encoding="utf-8"))
    table = cite_core.counts(found)
    over = {m: (r["total"], ceilings.get(m, 0)) for m, r in table.items() if r["total"] > ceilings.get(m, 0)}
    assert not over, (
        "cited tests that never reference their route (module: found, ceiling). Cite the test that drives each route:\n"
        + "\n".join(f"  {m}: {a} > {b}" for m, (a, b) in sorted(over.items()))
        + "\n" + "\n".join(f"  {module} {key} {cell}: {node} ({why})"
                            for module, key, cell, node, why in sorted(found) if module in over)
    )


def test_release_gate_has_no_suspect_citation(found):
    if os.environ.get("FLOW_GUARD_RELEASE") != "1":
        pytest.skip("report-only; the release gate runs with FLOW_GUARD_RELEASE=1")
    assert not found, cite_core.format_counts(cite_core.counts(found))


def test_citation_fixes_are_live_and_well_formed():
    """A fix whose dropped node is no longer cited is stale: delete it (the matrix file was corrected at the source)."""
    from tests.flows import cite_fixes

    raw = guard_core.load_registry(raw=True)[0]
    _fixed, problems = cite_fixes.apply_fixes(raw)
    assert not problems, "\n".join(f"  {k} {c}: {why}" for k, c, why in problems)
    missing = [(tuple(fix["key"]), fix["cell"], node) for fix in cite_fixes.load_fixes() for node in fix["add"]
               if not guard_core.node_exists(node)]
    assert missing == [], missing


def test_allowlist_entries_are_reasoned_and_real():
    items = cite_core.load_allowlist()
    assert all(len(i["reason"].strip()) >= guard_core.MIN_REASON for i in items)
    assert all(guard_core.node_exists(i["node"]) for i in items)


@pytest.mark.django_db
def test_backup_control_preflight_can_rerun_without_advancing_the_restore(tmp_path, monkeypatch, settings):
    from io import StringIO

    from django.core.management import call_command

    from apps.audit.models import AuditLog
    from apps.backup.management.commands.backup_control import Command
    from apps.backup.models import RestoreOperation
    from tests.backup.import_preflight_test_support import SOURCE_HASH
    from tests.backup.test_archive_manifest_v3 import _permit_remaining_preflight
    from tests.fork_parity.test_fx_l_backup import _selected_restore

    fixture, restore = _selected_restore(tmp_path)
    _permit_remaining_preflight(monkeypatch, settings, tmp_path)
    monkeypatch.setattr(Command, "_build_info", staticmethod(lambda: {"source_hash": SOURCE_HASH}))
    args = ("backup_control", "preflight", str(restore.pk), "--encrypted-file", str(fixture.encrypted),
            "--decrypted-bundle", str(fixture.bundle))

    output = StringIO()
    call_command(*args, stdout=output)
    restore.refresh_from_db()
    assert (output.getvalue().strip(), restore.stage) == ("preflight-ok", RestoreOperation.Stage.PREFLIGHT)
    heartbeat = restore.supervisor_heartbeat_at
    assert heartbeat is not None
    audits = AuditLog.objects.filter(action="backup.restore_stage_changed", target_id=str(restore.pk))
    assert audits.get().meta == {"before": "claimed", "after": "preflight"}

    replay = StringIO()
    call_command(*args, stdout=replay)
    restore.refresh_from_db()
    assert (replay.getvalue(), restore.stage, restore.supervisor_heartbeat_at) == (
        output.getvalue(), RestoreOperation.Stage.PREFLIGHT, heartbeat,
    )
    assert audits.count() == 1
