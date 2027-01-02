from pathlib import Path

import pytest

from apps.tenant_migration.source_gate_guards import (
    SourceGateCoverageError,
    validate_object_mutation_coverage,
    validate_http_coverage,
    validate_source_gate_coverage,
    validate_task_coverage,
)
from apps.tenant_migration.source_gate_fanout_guards import (
    validate_fanout_gate_coverage,
)
from apps.tenant_migration.source_gate_http_guards import (
    validate_authenticated_http_boundary,
)


def _write(path, relative, content):
    target = Path(path) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def test_real_application_tree_has_total_source_gate_coverage():
    coverage = validate_source_gate_coverage()

    assert coverage["tasks"]
    assert coverage["webhooks"]
    assert coverage["http"]
    assert coverage["lifecycle"]
    assert coverage["objects"]
    assert coverage["fanouts"]
    assert "apps.events.views_checkin_station.EventStationSessionView.delete" in {
        entry.target for entry in coverage["http"] if entry.participates
    }
    assert "apps.data_export.services._fail_job" in {entry.target for entry in coverage["objects"]}


def test_event_personal_broadcast_task_resolves_its_campaign_tenant():
    from apps.tenant_migration.gate_policy import TASK_TENANT_RESOLVERS

    assert TASK_TENANT_RESOLVERS["apps.events.broadcast_channels.event_broadcast_channels"] == (
        "events.EventBroadcast", 0, "makerspace_id"
    )


def test_abandoned_upload_cleanup_is_gated_but_reconciliation_is_coordination():
    from apps.tenant_migration.gate_policy import (
        FANOUT_GATE_PARTICIPANTS,
        OBJECT_MUTATION_PARTICIPANTS,
        TASK_INTERNAL_PARTICIPANTS,
    )

    coverage = validate_source_gate_coverage()
    assert "apps.evidence.tasks.cleanup_abandoned_evidence_uploads_task" in TASK_INTERNAL_PARTICIPANTS
    sweep = "apps.evidence.abandoned_upload_cleanup.sweep_abandoned_evidence_uploads"
    assert sweep in FANOUT_GATE_PARTICIPANTS and sweep in coverage["fanouts"]
    assert "apps.evidence.abandoned_upload_cleanup._sweep_makerspace" in OBJECT_MUTATION_PARTICIPANTS
    worker = "apps.evidence.abandoned_upload_reconciliation._reconcile_receipt"
    assert "MIGRATED_OUT" in OBJECT_MUTATION_PARTICIPANTS[worker]
    # Reconciliation must never take a tenant gate: it outlives the tenant.
    assert not any("reconciliation" in name for name in coverage["fanouts"])


def test_task_guard_rejects_deliberate_nonparticipant(tmp_path):
    _write(
        tmp_path,
        "leak/tasks.py",
        "from celery import Task, shared_task\n"
        "@shared_task(base=Task)\n"
        "def escaped_task():\n"
        "    return None\n",
    )

    with pytest.raises(SourceGateCoverageError):
        validate_task_coverage(
            tmp_path, exemptions={}, resolvers={"apps.leak.tasks.escaped_task": ()},
            internal={},
        )


def test_task_guard_rejects_stale_exemption(tmp_path):
    with pytest.raises(SourceGateCoverageError, match="stale"):
        validate_task_coverage(
            tmp_path,
            exemptions={"apps.removed.tasks.old_task": "Removed task."},
            resolvers={},
            internal={},
        )


def test_fanout_guard_rejects_a_raw_per_item_tenant_gate(tmp_path):
    _write(
        tmp_path,
        "leak/tasks.py",
        "def unsafe_fanout(items):\n"
        "    for item in items:\n"
        "        with tenant_write(item.makerspace_id):\n"
        "            item.save()\n",
    )

    with pytest.raises(SourceGateCoverageError, match="skip-and-count"):
        validate_fanout_gate_coverage(
            tmp_path, participants={}, error_class=SourceGateCoverageError
        )


def test_fanout_guard_rejects_an_ignored_frozen_tenant_signal(tmp_path):
    _write(
        tmp_path,
        "leak/tasks.py",
        "def unsafe_fanout(items, counts):\n"
        "    for item in items:\n"
        "        with fanout_tenant_write(\n"
        "            item.makerspace_id, operation='unsafe', counts=counts\n"
        "        ) as should_process:\n"
        "            item.save()\n",
    )

    with pytest.raises(SourceGateCoverageError, match="ignore"):
        validate_fanout_gate_coverage(
            tmp_path,
            participants={"apps.leak.tasks.unsafe_fanout": "Unsafe."},
            error_class=SourceGateCoverageError,
        )


def test_object_guard_rejects_deliberate_nonparticipant(tmp_path):
    _write(
        tmp_path,
        "leak/service.py",
        "from apps.evidence import storage\n"
        "def escaped_delete(key):\n"
        "    storage.delete_object(key)\n",
    )

    with pytest.raises(SourceGateCoverageError, match="object mutations"):
        validate_object_mutation_coverage(tmp_path, participants={})


def test_object_guard_rejects_stale_participation(tmp_path):
    with pytest.raises(SourceGateCoverageError, match="stale"):
        validate_object_mutation_coverage(
            tmp_path,
            participants={"apps.removed.service.old_delete": "Removed call site."},
        )


def test_event_update_storage_mutation_tracks_its_split_service_owner():
    from apps.tenant_migration.gate_policy import OBJECT_MUTATION_PARTICIPANTS

    owner = "apps.events.services_event_details.update_event"
    old_owner = "apps.events.services.update_event"
    entries = validate_object_mutation_coverage()
    targets = {entry.target for entry in entries}
    assert owner in targets
    assert owner in OBJECT_MUTATION_PARTICIPANTS
    assert old_owner not in targets
    assert old_owner not in OBJECT_MUTATION_PARTICIPANTS

    stale_participants = dict(OBJECT_MUTATION_PARTICIPANTS)
    stale_participants[old_owner] = stale_participants.pop(owner)
    with pytest.raises(SourceGateCoverageError, match="stale object-mutation participation"):
        validate_object_mutation_coverage(participants=stale_participants)


def test_http_guard_rejects_deliberate_unscoped_anonymous_write(tmp_path):
    _write(
        tmp_path,
        "leak/views.py",
        "from rest_framework.permissions import AllowAny\n"
        "class EscapedView:\n"
        "    permission_classes = [AllowAny]\n"
        "    def post(self, request):\n"
        "        boundary_tenant_write(123)\n"
        "        return mutate_tenant()\n",
    )

    with pytest.raises(SourceGateCoverageError, match="anonymous HTTP mutations"):
        validate_http_coverage(tmp_path, exemptions={}, participants={})


def test_http_guard_rejects_mutating_custom_authenticator(tmp_path):
    _write(
        tmp_path,
        "leak/views.py",
        "class EscapedView:\n"
        "    authentication_classes = [DifferentAuthentication]\n"
        "    def post(self, request):\n"
        "        return mutate_tenant()\n",
    )

    with pytest.raises(SourceGateCoverageError, match="overrides"):
        validate_authenticated_http_boundary(tmp_path, SourceGateCoverageError)


def test_unattached_space_image_cleanup_runs_only_inside_tenant_resolved_routes():
    """The object registry vouches for this function, so its callers must stay behind the middleware's boundary."""
    from apps.makerspaces.origin_scope_routes_catalog import MODEL_LOOKUPS
    from apps.tenant_migration.gate_policy import HTTP_EXEMPTIONS
    from apps.tenant_migration.middleware import SELF_LOCKING_HTTP_ROUTES
    from apps.tenant_migration.source_gate_ast import APPS_DIR

    callers = {
        path.relative_to(APPS_DIR).as_posix() for path in Path(APPS_DIR).rglob("*.py")
        if "cleanup_unattached_space_image(" in path.read_text(encoding="utf-8-sig")
    }
    assert callers == {
        "bookings/services_images.py", "bookings/views_admin_space_detail.py", "bookings/views_gallery.py",
    }
    for route in ("admin-bookable-space-image-finalize", "admin-bookable-space-photos"):
        assert MODEL_LOOKUPS[route] == ("bookings.BookableSpace", "makerspace_id")
        assert route not in HTTP_EXEMPTIONS and route not in SELF_LOCKING_HTTP_ROUTES


def test_a_storage_module_handed_in_as_an_argument_is_still_seen(tmp_path):
    """The clean-up of a refused space image takes its storage as an argument, and the guard could not see it."""
    module = tmp_path / "demo"
    module.mkdir()
    (module / "services.py").write_text(
        "def seen(key, *, storage):\n    storage.delete_object(key)\n\n\n"
        "def nested(storage):\n    def run(key):\n        storage.delete_object(key)\n    return run\n\n\n"
        "def unrelated(key, *, basket):\n    basket.delete_object(key)\n", encoding="utf-8")
    from apps.tenant_migration.source_gate_object_guards import discover_object_mutations

    found = {entry.target.rsplit("services.", 1)[-1] for entry in discover_object_mutations(tmp_path)}
    assert found == {"seen", "nested.run"}


def _entries(tmp_path, source):
    from apps.tenant_migration.source_gate_object_guards import discover_object_mutations

    module = tmp_path / "demo"
    module.mkdir()
    (module / "services.py").write_text(source, encoding="utf-8")
    return {entry.target.rsplit("services.", 1)[-1]: entry.participates for entry in discover_object_mutations(tmp_path)}


def test_delete_keys_needs_the_boundary_around_the_call_itself(tmp_path):
    """Rows are locked before and after the storage call, not during it: a freeze could start in between."""
    found = _entries(tmp_path, (
        "from apps.events.submissions.storage_cleanup import delete_keys\n\n\n"
        "def outside(store, keys):\n    delete_keys(store, keys)\n\n\n"
        "def beside(store, keys):\n    with shared_boundary(1):\n        pass\n    delete_keys(store, keys)\n\n\n"
        "def asserted(store, keys):\n    assert_write_allowed(1)\n    delete_keys(store, keys)\n\n\n"
        "def held(store, keys):\n    with shared_boundary(1):\n        delete_keys(store, keys)\n"))
    assert found == {"outside": False, "beside": False, "asserted": False, "held": True}


def test_a_print_file_deletion_needs_the_boundary_around_the_call_itself(tmp_path):
    """aud-security r4 R4: ``print_storage.delete`` is ``delete_keys`` under another name."""
    found = _entries(tmp_path, (
        "from apps.events.certificates import print_storage\nfrom apps.events.certificates import print_storage as files\n"
        "from apps.events.certificates.print_storage import delete as remove\n\n\n"
        "def asserted(key):\n    assert_write_allowed(1)\n    print_storage.delete(key)\n\n\n"
        "def renamed(key):\n    assert_write_allowed(1)\n    files.delete(key)\n\n\n"
        "def alone(key):\n    assert_write_allowed(1)\n    remove(key)\n\n\n"
        "def held(key):\n    with shared_boundary(1):\n        print_storage.delete(key)\n"))
    assert found == {"asserted": False, "renamed": False, "alone": False, "held": True}


def test_a_deletion_or_write_behind_any_storage_name_is_seen(tmp_path):
    found = _entries(tmp_path, (
        "from apps.events.certificates import print_storage\nfrom apps.x import FinanceStorage, parts\n"
        "from .storage import delete as remove, put\n\n\n"
        "def module():\n    print_storage.delete('k')\n\n\n"
        "def made():\n    FinanceStorage(bucket_name='b').delete('k')\n\n\n"
        "def handed(photo_storage):\n    photo_storage.put_object('k')\n\n\n"
        "def direct():\n    put('k', b'')\n\n\n"
        "def renamed():\n    remove('k')\n\n\n"
        "def rows(queryset):\n    queryset.delete()\n    parts.delete()\n"))
    assert found == {"module": False, "made": False, "handed": False, "direct": False, "renamed": False}


def test_every_place_that_removes_all_versions_holds_the_boundary_or_says_why():
    import ast
    from importlib import import_module

    from apps.tenant_migration.gate_policy import OBJECT_MUTATION_PARTICIPANTS
    from apps.tenant_migration.source_gate_ast import APPS_DIR, held_by_boundary, parents, trees

    outside = set()
    for path, module, tree in trees(APPS_DIR):
        above = parents(tree)
        outside |= {module for call in ast.walk(tree) if isinstance(call, ast.Call)
                    and ast.unparse(call.func).split(".")[-1] == "delete_keys" and not held_by_boundary(call, above)}
    assert outside == {
        "apps.accounts.saved_details.lifecycle", "apps.events.certificates.print_storage",
        "apps.events.staged_forms.storage",  # its one caller, retention.cleanup_one, holds the boundary
    }
    reason = OBJECT_MUTATION_PARTICIPANTS["apps.payments.event_payouts.cleanup.delete_one"]
    assert "on purpose" in reason and import_module("apps.payments.event_payouts.cleanup").delete_one
