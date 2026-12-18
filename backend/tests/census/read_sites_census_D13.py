"""Actual-reader proof obligations. Home-module probes never discharge these.

Each entry names the reader and a test which traces EVERY discovered call line in
that reader, on/off/restored, and asserts an independently supplied exact result.
Uncovered sites remain ordinary census failures (not product-defect xfails).
"""
import sys

from tests.census.link_additions_census_D13 import LOCKED_GATE_READS
from tests.census.links_census_D13 import BACKEND, gate_sites

UNITS = "tests/census/test_connections_census_D13_units.py::"
KIOSK = "tests/census/test_connections_census_D13_kiosk.py::"
MEMBERSHIP = "tests/census/test_connections_census_D13_membership_readers.py::"
READ_PROOFS = {
    ("apps/card_designs/unit_chain.py", "chain", upstream): UNITS + "test_card_unit_chain_reads_the_live_membership_switch"
    for upstream in ("membership", "feature:membership.units")
}
READ_PROOFS.update({
    ("apps/payments/unit_instructions.py", "resolve_unit_instructions", "feature:membership.units"):
        UNITS + "test_payment_instructions_read_the_live_units_feature",
})
READ_PROOFS.update({
    ("apps/admin_api/bulk_import_members_units.py", "resolve_import_unit", upstream):
        UNITS + "test_import_unit_resolution_reads_the_live_membership_switch"
    for upstream in ("membership", "feature:membership.units")
})
READ_PROOFS.update({
    ("apps/hardware_requests/kiosk_command_policy.py", "capabilities_live", upstream):
        KIOSK + "test_kiosk_registry_switch_is_read_by_the_real_operation_policy"
    for upstream in ("scanner", "evidence_uploads", "feature:inventory.kiosk", "feature:inventory.self_checkout")
})
READ_PROOFS.update({
    ("apps/card_designs/staff_card_access.py", "space_for", upstream):
        MEMBERSHIP + "test_staff_card_access_runs_its_membership_wrapper"
    for upstream in ("membership", "feature:membership.staff_cards")
})
READ_PROOFS.update({
    ("apps/admin_api/bulk_import_members_apply.py", "apply_members", upstream):
        MEMBERSHIP + "test_member_import_apply_runs_its_locked_membership_wrapper"
    for upstream in ("membership", "feature:membership.import")
})
READ_PROOFS.update({
    # 1290 sweep: scope_member_renewal read added by 05fe8a131; proof at test_connections_census_D13_membership_readers.py::test_account_only_renewal_scopes_to_the_exact_borrower; guard at backend/apps/hardware_requests/renewal_workflow.py:46
    ("apps/hardware_requests/renewal_workflow.py", "scope_member_renewal", "membership"):
        MEMBERSHIP + "test_account_only_renewal_scopes_to_the_exact_borrower",
})

from tests.census.reader_families_census_D13 import generated_proofs

READ_PROOFS.update(generated_proofs())
READ_PROOFS.update(LOCKED_GATE_READS)
READ_PROOFS.update({
    ("apps/hardware_requests/self_checkout_views.py", "_require_return_access", "feature:inventory.self_checkout"):
        "tests/census/test_connections_census_D13_r14_readers.py::test_tool_return_reads_switch_and_only_refuses_without_a_loan",
    ("apps/card_designs/views_print_face.py", "DeskPrintRecordMixin.post", "feature:membership.card_desk_print"):
        "tests/census/test_connections_census_D13_r14_readers.py::test_desk_print_batch_reads_locked_feature_and_records_once",
})
READ_PROOFS.update({
    ("apps/operations/views_problem_reports.py", "_require_problem_reporting", upstream):
        "tests/census/test_connections_census_D13_r14_readers.py::test_problem_report_queue_reads_lending_switches_without_reports"
    for upstream in ("request_workflow", "feature:inventory.self_checkout")
})
READ_PROOFS.update({
    (path, function, upstream): (
        "tests/census/test_connections_census_D13_machine_quizzes.py::"
        "test_quiz_readers_apply_each_switch_without_changing_a_machine_or_attempt"
    )
    for upstream in ("membership", "feature:membership.quizzes")
    for path, function in (
        ("apps/admin_api/views_machine_quiz.py", "MachineQuizView.get"),
        ("apps/admin_api/views_machine_quiz.py", "MachineQuizView.patch"),
        ("apps/machines/access_grants.py", "passing_quiz_ids"),
        ("apps/machines/views_member_machine_access.py", "_required_tests"),
    )
})
READ_PROOFS.update({
    (path, function, "asset_units"): (
        "tests/census/test_connections_census_D13_inventory_stock.py::"
        "test_stock_preview_and_creation_read_asset_units_and_preserve_existing_stock"
    )
    for path, function in (
        ("apps/admin_api/bulk_import_rows.py", "initial_stock_problem"),
        ("apps/admin_api/serializers_inventory_products.py", "InventoryProductAdminCreateSerializer.create"),
    )
})
READ_PROOFS.update({
    ("apps/admin_api/views_machine_quiz.py", function, "machines"): (
        "tests/census/test_connections_census_D13_machine_quizzes.py::"
        "test_machine_module_guards_quiz_settings_and_shadows_the_locked_write"
    )
    for function in ("_machine", "MachineQuizView.patch")
})
READ_PROOFS.update({
    ("apps/hardware_requests/permissions.py", "scope_direct_loan_list", "feature:inventory.self_checkout"): (
        "tests/census/test_connections_census_D13_direct_loan_list.py::"
        "test_direct_loan_list_keeps_only_open_returns_while_lending_is_off"
    ),
    ("apps/boxes/api_views_eligibility.py", "_allowed_scanner_actions", "containers"): (
        "tests/census/test_connections_census_D13_inventory_stock.py::"
        "test_box_qr_contents_action_reads_the_container_switch"
    ),
    ("apps/payments/connect.py", "create_onboarding", "payments"): (
        "tests/census/test_connections_census_D13_stripe_onboarding.py::"
        "test_connect_onboarding_reads_locked_payment_switch_before_creating_state"
    ),
    ("apps/event_reimbursements/transactions.py", "command.revalidate", "events"): (
        "tests/census/test_connections_census_D13_reimbursement_admission.py::"
        "test_reimbursement_revalidation_refuses_when_events_switch_off_after_admission"
    ),
})
READ_PROOFS.update({
    (path, function, upstream): (
        "tests/census/test_connections_census_D13_locked_inventory.py::"
        "test_locked_inventory_and_machine_writes_hide_the_fence_when_the_module_is_off"
    )
    for path, function, upstream in (
        ("apps/tenant_migration/http_tenant_authority.py", "_asset_edit", "asset_units"),
        ("apps/tenant_migration/http_tenant_authority.py", "_asset_edit", "public_inventory"),
        ("apps/tenant_migration/http_tenant_authority.py", "_asset_retire", "asset_units"),
        ("apps/tenant_migration/http_tenant_authority.py", "_asset_retire", "public_inventory"),
        ("apps/tenant_migration/http_tenant_authority.py", "_inventory_edit", "public_inventory"),
        ("apps/tenant_migration/http_tenant_authority_machines.py", "_type_write", "machines"),
    )
})
READ_PROOFS.update({
    (path, function, upstream): (
        "tests/census/test_connections_census_D13_locked_loans.py::"
        "test_locked_loan_commands_hide_the_fence_when_the_lending_switch_is_off"
    )
    for path, function, upstream in (
        ("apps/tenant_migration/http_tenant_authority.py", "_member_renew", "request_workflow"),
        ("apps/tenant_migration/http_tenant_authority.py", "_member_renew", "feature:loans.renewals"),
        ("apps/tenant_migration/http_tenant_authority.py", "_member_withdraw", "request_workflow"),
        ("apps/tenant_migration/http_tenant_authority.py", "_member_withdraw", "feature:loans.enabled"),
        ("apps/tenant_migration/http_tenant_authority.py", "_member_withdraw", "feature:loans.withdrawals"),
        ("apps/tenant_migration/http_tenant_authority.py", "_staff_loan", "feature:loans.renewals"),
        ("apps/tenant_migration/http_tenant_authority_loans.py", "_direct_issue", "feature:inventory.self_checkout"),
        ("apps/tenant_migration/http_tenant_authority_loans.py", "_direct_return", "feature:inventory.self_checkout"),
        ("apps/tenant_migration/http_tenant_authority_loans.py", "_waitlist_join", "feature:loans.waitlist"),
        ("apps/tenant_migration/http_tenant_authority_loans.py", "_waitlist_leave", "request_workflow"),
        ("apps/tenant_migration/http_tenant_authority_loans.py", "_waitlist_leave", "feature:loans.enabled"),
    )
})
READ_PROOFS.update({
    ("apps/tenant_migration/http_tenant_protocols.py", "admits_station_pin", upstream): (
        "tests/census/test_connections_census_D13_station_admission.py::"
        "test_station_pin_fence_admission_conceals_the_lock_when_the_capability_is_off"
    )
    for upstream in ("feature:events.offline_checkin", "feature:inventory.kiosk")
})
READ_PROOFS.update({
    ("apps/operations/services_qr_assets.py", function, "asset_units"): (
        "tests/census/test_connections_census_D13_asset_generation.py::"
        "test_asset_generation_services_refuse_dormant_units_before_writes"
    )
    for function in ("generate_assets_response", "generate_assets_with_qr")
})
READ_PROOFS.update({
    ("apps/admin_api/views_assets.py", "InventoryAssetRetireView.post", upstream): (
        "tests/census/test_connections_census_D13_inventory_stock.py::"
        "test_unit_retirement_rechecks_modules_and_keeps_stock_while_off"
    )
    for upstream in ("asset_units", "public_inventory")
})
READ_PROOFS.update({
    ("apps/operations/report_export_authority.py", "_member_reach", upstream): (
        "tests/census/test_connections_census_D13_report_reach.py::"
        "test_report_reach_reads_scope_switches_and_keeps_only_reachable_members"
    )
    for upstream in ("membership", "feature:membership.unit_scoped_staff", "feature:membership.grouping_scoped_staff")
})
READ_PROOFS.update({
    ("apps/admin_api/views_staff_roles.py", "policy", upstream): (
        "tests/census/test_connections_census_D13_staff_roles.py::"
        "test_staff_role_policy_hides_only_grants_for_the_disabled_module"
    )
    for upstream in ("bookings", "events", "machines", "shop")
})
READ_PROOFS.update({
    ("apps/admin_api/views_machine_public_queue.py", "_space", "machine_service"): (
        "tests/census/test_connections_census_D13_staff_roles.py::"
        "test_local_staff_queue_refusal_respects_machine_service_before_action_denial"
    ),
})

# Reviewed N/A reasons (checked premises) are not generated behaviour proofs; they are cited as `NA:` and validated by `_check`.
from tests.census.r21_na_census_D13 import lane_na_proofs, na_proofs  # noqa: E402
from tests.census.r21_retired_census_D13 import retired_proofs  # noqa: E402

READ_PROOFS.update({**na_proofs(), **retired_proofs(), **lane_na_proofs()})


class ReadTrace(set):
    """Line reach alone cannot prove the second operand of a short-circuit read."""
    def __init__(self):
        super().__init__()
        self.switches = set()


def observed(call):
    lines = ReadTrace()
    previous = sys.gettrace()

    def trace(frame, event, argument):
        filename = frame.f_code.co_filename.replace("\\", "/")
        prefix = BACKEND.as_posix() + "/apps/"
        if not filename.lower().startswith(prefix.lower()):
            return None
        if event == "line":
            path = "apps/" + filename[len(prefix):]
            lines.add((path, frame.f_lineno))
        # `require_module_for_servable` reads the tenant's `enabled_modules` directly, then `module_available` only when that
        # passed, so an off tenant never reaches the second read: the call itself is the read of the tenant switch.
        if event == "call" and frame.f_code.co_name in {
                "module_enabled", "feature_enabled", "configuration_feature_enabled", "module_available",
                "require_module_for_servable"}:
            key = next((frame.f_locals[name] for name in ("module_key", "feature_key", "key")
                        if isinstance(frame.f_locals.get(name), str)), None)
            if key is not None:
                upstream = key if frame.f_code.co_name in {"module_enabled", "module_available", "require_module_for_servable"} else "feature:" + key
                caller = frame.f_back
                while caller is not None:
                    caller_file = caller.f_code.co_filename.replace("\\", "/")
                    if not caller_file.lower().startswith(prefix.lower()):
                        break
                    lines.switches.add(("apps/" + caller_file[len(prefix):], caller.f_lineno, upstream))
                    caller = caller.f_back
        return trace

    sys.settrace(trace)
    try:
        return call(), lines
    finally:
        sys.settrace(previous)


def reader_cycle(space, upstream, call, *, expected_on, expected_off, readers, retained=(), lines=None, off_only=()):
    """Run the downstream reader, not a replacement gate or the app's unrelated home route.

    `lines` narrows the required sites for a reader whose other lines for this key are proven structurally
    unreadable by their own census test (a short-circuit operand that is never independently evaluated)."""
    from tests.census.creator_observations_census_D01 import snapshot
    from tests.census.switches_census_D13 import flip_module, set_feature
    before = snapshot(retained)
    original_features = set(space.enabled_features)
    original_modules = set(space.enabled_modules)
    required = {(path, line) for (_, key), sites in gate_sites().items() if key == upstream
                for path, function, line in sites if (path, function) in readers
                and (lines is None or line in lines)}
    assert required, (upstream, readers, "reader has no discovered read site")
    assert set(off_only) <= required, (upstream, "stale off-only read", off_only)
    from tests.census.switches_census_D13 import upstream_switch
    if upstream_switch(upstream)[0] == "none":
        import pytest
        from apps.audit.models import AuditLog
        from apps.makerspaces.module_install import ModuleInstallError, uninstall_module
        assert expected_off == expected_on, "A core module has no tenant-off outcome"
        audits_before = set(AuditLog.objects.values_list('pk', flat=True))
        for attempt in range(2):
            result, executed = observed(call)
            assert result == expected_on and required <= executed
            assert {(path, line, upstream) for path, line in required} <= executed.switches
            if attempt == 0:
                with pytest.raises(ModuleInstallError) as refusal:
                    uninstall_module(space, upstream)
                assert str(refusal.value) == f"{upstream} is a core module and cannot be uninstalled."
        assert set(AuditLog.objects.values_list('pk', flat=True)) == audits_before
        assert snapshot(retained) == before
        return
    for phase, expected in (("on", expected_on), ("off", expected_off), ("restored", expected_on)):
        if phase != "on":
            kind, key = upstream_switch(upstream)
            if kind in {"feature", "master"}:
                set_feature(space, key, on=phase == "restored")
            else:
                if phase == "off":
                    _uninstall_dependents(space, upstream)
                flip_module(space, upstream, on=phase == "restored")
                if phase == "restored":
                    _reinstall_modules(space, original_modules)
                    for key in sorted(original_features - set(space.enabled_features)):
                        set_feature(space, key, on=True)
        result, executed = observed(call)
        assert result == expected, (upstream, phase, result, expected)
        expected_reads = required if phase == "off" else required - set(off_only)
        assert expected_reads <= executed, (upstream, phase, "unexecuted reads", sorted(expected_reads - executed))
        assert {(path, line, upstream) for path, line in expected_reads} <= executed.switches, (
            upstream, phase, "reader line ran but the switch operand did not", executed.switches)
        if phase != "off":
            assert not {(path, line, upstream) for path, line in off_only} & executed.switches
        assert snapshot(retained) == before, (upstream, phase, "retained data changed")


def _uninstall_dependents(space, key):
    """Switch off every installed module that requires `key`, so uninstalling `key` itself is permitted."""
    from apps.accounts.models import User
    from apps.makerspaces.module_install import ModuleInstallError, uninstall_module
    from tests.modules.switch_matrix_helpers import dependents_closure
    actor = User.objects.get(username="d13-settings-root")
    pending = set(dependents_closure(key))
    while True:
        space.refresh_from_db()
        installed = sorted(pending & set(space.enabled_modules))
        if not installed:
            _drop_unsupported_features(space)
            return
        progressed = False
        for dependent in installed:
            try:
                uninstall_module(space, dependent, actor=actor)
                progressed = True
            except ModuleInstallError:
                continue
        assert progressed, (key, "dependents could not be uninstalled", installed)


def _drop_unsupported_features(space):
    """Drop every feature whose parent/required module is no longer installed, through the real settings writer."""
    from django.urls import reverse
    from apps.makerspaces.capability_validation import prune_features
    space.refresh_from_db()
    kept, dropped = prune_features(sorted(space.enabled_features or []), sorted(space.enabled_modules))
    if not dropped:
        return
    response = space._d13_settings_client.patch(
        reverse("admin-makerspace", args=[space.pk]), {"enabled_features": sorted(kept)}, format="json")
    assert response.status_code == 200, (response.status_code, getattr(response, "data", None))
    space.refresh_from_db()


def _reinstall_modules(space, modules):
    """Restore the modules the cycle uninstalled (dependents of the upstream), before their features return."""
    from apps.accounts.models import User
    from apps.makerspaces.module_install import install_module
    actor = User.objects.get(username="d13-settings-root")
    space.refresh_from_db()
    for key in sorted(set(modules) - set(space.enabled_modules)):
        install_module(space, key, actor=actor)
        space.refresh_from_db()
    assert set(modules) <= set(space.enabled_modules), (sorted(set(modules) - set(space.enabled_modules)),)
