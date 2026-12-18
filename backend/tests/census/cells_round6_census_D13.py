"""Round-6 direct proofs for the 19 HELD C3 ledger cells (CX9-RECONCILIATION.md), merged into the cell map.

Each added edge names the exact connection the hold described and cites ONLY direct D13 tests (real switch writers
with audits asserted, the downstream reader executed, exact outcomes both ways). Cells whose held edge needs a lane
outside `backend/tests/census` (frontend renderers) or a product fixture not yet written are listed in
`STILL_OPEN` with the reason; they are never reported as closed.
"""
P = 'tests/census/'
FREEZE = P + 'test_connections_census_D13_r6_freeze.py::'
KIOSK = P + 'test_connections_census_D13_r6_kiosk.py::'
MONEY = P + 'test_connections_census_D13_r6_money.py::'
ROUTES = P + 'test_connections_census_D13_r6_routes.py::'

R6_EDGES = {
    9: {'R6 personal-token import under read-only and source freeze, then restored': (
        FREEZE + 'test_delegated_token_import_is_refused_under_read_only_and_freeze_then_restored',
        FREEZE + 'test_read_only_enable_and_lift_are_each_audited_once_around_the_real_writer')},
    20: {'R6 evidence upload route under read-only, audited enable/lift, restored': (
        FREEZE + 'test_read_only_enable_and_lift_are_each_audited_once_around_the_real_writer',)},
    89: {'R6 stocktake route under read-only, audited enable/lift, restored': (
        FREEZE + 'test_read_only_enable_and_lift_are_each_audited_once_around_the_real_writer',)},
    26: {'R6 kiosk direct-handout registry reads of evidence_uploads/scanner/self_checkout/kiosk': (
        KIOSK + 'test_live_lease_recheck_reads_each_registry_switch',
        KIOSK + 'test_online_command_route_refuses_direct_operations_with_self_checkout_off_and_restores_them')},
    33: {'R6 ownerless inventory.consumables / inventory.self_checkout readers at real routes': (
        ROUTES + 'test_ownerless_capability_route_reads_its_switch_both_ways',)},
    152: {'R6 membership module + membership.public_plans read by the public offer builder': (
        P + 'test_connections_census_D13_r6_membership.py::'
            'test_public_offers_list_memberships_only_while_the_module_and_capability_are_on',)},
    182: {'R6 finance.donations master read by the real gates and public entry': (
        MONEY + 'test_donation_gates_and_public_entry_read_the_donations_master_both_ways',)},
    196: {'R6 donations master and billing.maker_checker at the real shop cash close': (
        MONEY + 'test_donation_gates_and_public_entry_read_the_donations_master_both_ways',
        MONEY + 'test_cash_close_proposes_a_second_check_only_while_maker_checker_is_on')},
    222: {'R6 tombstoned Events through the real export worker and single-use download': (
        P + 'test_connections_census_D13_r6_tombstones.py::'
            'test_tombstoned_events_rows_travel_through_the_real_export_worker_and_download',)},
    266: {'R6 events > reports.* readers (module + export/PDF capabilities)': (
        P + 'test_connections_census_D13_r6_reports.py::test_event_report_hints_read_each_reports_switch_both_ways',)},
}
# Cells with at least one edge that this round did NOT directly prove, and why (never counted as closed).
STILL_OPEN = {
    203: 'analytics capture/worker/download under TOMBSTONED_APPS: only the report route is proved in a child boot',
    217: 'backup restore and worker (run_backup_archive_task) under a tombstone: only capture is proved',
    240: 'frontend renderer tests (combined calendar page, email-settings panel) belong to the frontend lane',
    234: 'email-module settings panel hidden-when-off is a frontend renderer test (frontend lane); fallback is proved',
    289: 'tenant import worker task wrapper under a tombstone; materialize_tenant itself is proved in a child boot',
    152: 'the other membership-feature readers (wallet guest passes, dashboards, schedules) are separate gap sites',
}
