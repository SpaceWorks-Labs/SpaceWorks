"""Round-6 direct reader families: deployment-availability writers/projections and prerequisite-feature reads."""
from tests.census.round4_readers_census_D13 import family_cases

DEPLOYMENT_WRITERS = (
    ('apps/makerspaces/platform.py', 'module_enabled'),
    ('apps/makerspaces/module_install.py', 'replace_modules'),
    ('apps/makerspaces/module_install.py', 'apply_profile'),
    ('apps/makerspaces/space_pack_validation.py', 'validate_configuration'),
    ('apps/makerspaces/capability_eligibility.py', 'configuration_feature_enabled'),
    ('apps/makerspaces/capability_eligibility.py', 'unavailable_features'),
    ('apps/makerspaces/capability_projection.py', 'feature_flags_for_servable.effective'),
    ('apps/makerspaces/domain_settings.py', 'describe'),
)
PREREQUISITE_READERS = (('apps/makerspaces/capability_eligibility.py', 'configuration_feature_enabled'),)
LOANS_MASTER_READERS = (('apps/makerspaces/platform.py', 'inventory_master_allows'),)
LIVE_LEASE_READERS = (('apps/hardware_requests/replay_authorization.py', 'ReplayIdentity.live'),)
REPORT_HINT_READERS = (('apps/events/serializers_event_details.py', 'EventAdminSerializer.get_report_features'),)
DONATION_READERS = (
    ('apps/payments/donations/gates.py', 'public_space'),
    ('apps/payments/donations/gates.py', 'require_fundraising_locked'),
    ('apps/payments/donations/gates.py', 'staff_space'),
    ('apps/payments/donations/nonprofit.py', 'donate_entry_enabled'),
)
CASH_READERS = (('apps/shop/services_cash.py', 'close_cash'),)
OWNERLESS_ROUTES = (
    ('apps/inventory/views_consumables.py', '_space', 'feature:inventory.consumables'),
    ('apps/hardware_requests/direct_loan_views.py', 'DirectLoanListCreateView.get_queryset', 'feature:inventory.self_checkout'),
    ('apps/hardware_requests/direct_loan_views.py', 'DirectLoanMemberListView.get_queryset', 'feature:inventory.self_checkout'),
)
PUBLIC_OFFER_READERS = (('apps/inventory/public_offers.py', 'build_public_offers'),)
PREFIX = 'tests/census/test_connections_census_D13_deployment_writers.py::'


def round6_proofs():
    proofs = {case: PREFIX + 'test_cold_start_writers_and_projections_keep_tenant_configuration'
              for case in family_cases(DEPLOYMENT_WRITERS, features=False)}
    proofs.update({case: PREFIX + 'test_configuration_policy_reads_each_prerequisite_feature_both_ways'
                   for case in family_cases(PREREQUISITE_READERS, features=True)})
    proofs.update({case: PREFIX + 'test_inventory_master_switch_changes_inventory_only_modules_through_the_real_writer'
                   for case in family_cases(LOANS_MASTER_READERS, features=True)})
    for readers, suffix, function in (
        (LIVE_LEASE_READERS, 'r6_kiosk', 'test_live_lease_recheck_reads_each_registry_switch'),
        (REPORT_HINT_READERS, 'r6_reports', 'test_event_report_hints_read_each_reports_switch_both_ways'),
    ):
        for features in (False, True):
            proofs.update({case: f'tests/census/test_connections_census_D13_{suffix}.py::{function}'
                           for case in family_cases(readers, features=features)})
    money = 'tests/census/test_connections_census_D13_r6_money.py::'
    proofs.update({case: money + 'test_donation_gates_and_public_entry_read_the_donations_master_both_ways'
                   for case in family_cases(DONATION_READERS, features=True) if case[2] == 'feature:finance.donations'})
    proofs.update({case: money + 'test_cash_close_proposes_a_second_check_only_while_maker_checker_is_on'
                   for case in family_cases(CASH_READERS, features=True) if case[2] == 'feature:billing.maker_checker'})
    proofs.update({case: 'tests/census/test_connections_census_D13_r6_routes.py::'
                   'test_ownerless_capability_route_reads_its_switch_both_ways'
                   for case in family_cases(tuple((p, f) for p, f, _ in OWNERLESS_ROUTES), features=True)
                   if case in OWNERLESS_ROUTES})
    proofs.update({case: 'tests/census/test_connections_census_D13_r6_membership.py::'
                   'test_public_offers_list_memberships_only_while_the_module_and_capability_are_on'
                   for features in (False, True) for case in family_cases(PUBLIC_OFFER_READERS, features=features)
                   if case[2] in {'membership', 'feature:membership.public_plans'}})
    return proofs
