"""Round 16 (decision 670): (case, key) pairs closed by `shadow_cycle` instead of `reader_cycle`.

Each pair was DEFERRED in round 14 because an earlier unconditional guard of the same reader answers first while the key is
off (an inventory-only module follows `loans.enabled`; `bookings.broadcasts` requires `notifications` and `email`;
`membership.self_export` requires `member_accounts`). `shadow_census_D13` proves it per line: the line runs and reads its
operand while the key is on, and while it is off an earlier guard the platform reads as off refuses instead.
"""
PREFIX = 'tests/census/test_connections_census_D13_r20_shadow.py::'
SHADOW = PREFIX + 'test_shadowed_switch_line_is_read_on_and_refused_by_its_guard_off'

PAIRS = (
    ('r16_loan_member_space', 'feature:loans.enabled'),
    ('r17_booking_picker', 'feature:loans.enabled'),
    ('r17_public_catalogue', 'feature:loans.enabled'),
    ('r17_request_actor', 'feature:loans.enabled'),
    ('r18_equipment_gates', 'feature:loans.enabled'),
    ('r18_picker', 'feature:loans.enabled'),
    ('r18_planning_event', 'feature:loans.enabled'),
    ('r18_staff_desk', 'feature:loans.enabled'),
    ('r18_withdraw', 'feature:loans.enabled'),
    ('r16_subject_makerspace', 'member_accounts'),
    ('r20_asset_patch', 'asset_units'),
    ('r20_asset_status', 'asset_units'),
    ('r21_plan_create', 'membership'),
    ('r21_plan_patch', 'membership'),
    ('r21_machine_create', 'machines'),
    ('r17_functional_links', 'feature:loans.enabled'),
    ('r17_kit_workflow', 'feature:loans.enabled'),
    ('r21_destination_create', 'telegram'),
    ('r21_destination_create', 'slack'),
    ('r21_destination_create', 'mattermost'),
    ('r21_destination_create', 'discord'),
    ('r21_destination_create', 'webhook'),
)


def all_pairs():
    from tests.census.r14_cases_census_D13 import lane_shadow_pairs
    pairs = PAIRS + lane_shadow_pairs()
    assert len(set(pairs)) == len(pairs), 'a shadow pair is listed twice'
    return pairs


def shadow_cases():
    from tests.census.r14_cases_census_D13 import raw_cases
    from tests.census.r20_cases_census_D13 import CASES
    from tests.census.r21_shadow_cases_census_D13 import CASES as R21
    cases = {**raw_cases(), **CASES, **R21}
    return {pair: cases[pair[0]] for pair in all_pairs()}


# Read in both states and refused by another switch's guard while off: proved by a test of its own.
BORROWING = ('apps/hardware_requests/member_history_views.py', 'MemberBorrowingHistoryView.get_queryset',
             'feature:loans.enabled')
BORROWING_PROOF = ('tests/census/test_connections_census_D13_borrowing_history.py::'
                   'test_history_keeps_an_item_still_held_while_lending_is_off')


# Its guard for `membership`, which requires these accounts, sits in the function it calls: a test of its own.
OWN = ('apps/makerspaces/self_service_access.py', 'own_membership', 'member_accounts')
OWN_PROOF = ('tests/census/test_connections_census_D13_own_membership.py::'
             'test_own_membership_needs_member_accounts_even_where_membership_stayed_on')


def shadow_proofs():
    return {**{(*case.reader, key): SHADOW for (_, key), case in shadow_cases().items()},
            BORROWING: BORROWING_PROOF, OWN: OWN_PROOF}
