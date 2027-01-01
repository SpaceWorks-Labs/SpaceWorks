"""Reviewed calendar sites introduced by the decision-575 product defect fixes.

Executable scalar cases cover account/tenant dates; the existing monthly summary
case and November-first regression cover the canonical wall-bound normalization.
"""
EXEMPTIONS = {
    'apps/accounts/saved_details/age.py::validate_dob#calendar-bypass:1': ('94ff848a2638b3e6f9d3c776c6ec63a7617b259d24c2d76cfc633b6bef4bef73',
        'Account-only fallback uses an aware instant in explicit platform TIME_ZONE; tenant/event callers supply today.'),
    'apps/makerspaces/account_profile_children_views.py::AchievementSerializer.validate_achieved_on#date-extraction:1': ('a4e7674b1de3fc9eb9b5f3ca5ea9941886bc6231279bd95877efc1c49df07c27', 'An account profile spans spaces, so the limit is today in UTC+14, the earliest zone, and only a day that has begun nowhere is refused (decision 2236).'),
    'apps/makerspaces/account_profile_children_views.py::AchievementSerializer.validate_achieved_on#calendar-bypass:1': ('dbd132ca072058fa3b4d9eca96da3a9dc6f3aeb39025824d18a3735d17b2c7dc',
        'Account-only achievement fallback explicitly uses the platform zone; tenant branch uses to_local.'),
    'apps/makerspaces/membership_summary.py::_first_of_next_month#zone-construction:1': ('e8d13674d535fa018b18144e2513d9f51a6578bdec736f4a4d1913b643f1aa89',
        'Resolves only the zone argument for canonical _wall_bound, which normalizes the scheduled local 08:00 instant.'),
}
GAPS = {}
DEFECTS = {}
