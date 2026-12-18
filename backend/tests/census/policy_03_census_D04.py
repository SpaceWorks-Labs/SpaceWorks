"""UTC accounting exceptions reviewed against the month-start code contract.

managed_hosting/enforcement.py::_month_start and platform_limits.py::_month_start
construct midnight UTC explicitly. Claim-intent quota_month and
platform_quota_month are join keys into those periods, never local deadlines.
The _create_email_log marker additionally has an executable round-two proof.
Daily counter conversions remain unresolved in policy_02, not exempted here.
FIX-776 re-check (decision 681): extra_quota_counters.month_start and space_quotas.month_start take NO tenant
argument and read only the clock; the quota month is one deployment-wide platform billing period that
platform_limits (all spaces) joins by its "%Y-%m" key, so it cannot be space-local. The counters receive a space
only to filter their rows. N/A stays proven by quota_cases_census_D04 and round11_mk_01 (UTC literals).
"""
EXEMPTIONS = {
    'apps/integrations/dispatch_outbox.py::_create_email_log#date-extraction:1': (
        'a78e64eb28e08f4d5722a3515a55fe08ff015e06b845e8d2a821f0b002bd5050',
        'quota_month joins enforcement._month_start UTC accounting; it is not a tenant-local deadline.'),
    'apps/integrations/dispatch_outbox.py::_create_email_log#date-extraction:2': (
        'a78e64eb28e08f4d5722a3515a55fe08ff015e06b845e8d2a821f0b002bd5050',
        'A resumed intent reserves enforcement._month_start UTC accounting, preserving the original row date.'),
    'apps/integrations/dispatch_outbox.py::_reserve_email#date-extraction:1': (
        '989917787998c0aac4ae197d2d707250c3e001e3ab3264363aa2b428885e7ea6',
        'month is the explicit UTC enforcement._month_start; its date is the quota_month join key.'),
    'apps/integrations/dispatch_outbox.py::_reserve_email#date-extraction:2': (
        '989917787998c0aac4ae197d2d707250c3e001e3ab3264363aa2b428885e7ea6',
        'month is the explicit UTC enforcement._month_start; this predicate counts reserved claim-intent slots.'),
    'apps/integrations/dispatch_outbox.py::_reserve_email#date-extraction:3': (
        '989917787998c0aac4ae197d2d707250c3e001e3ab3264363aa2b428885e7ea6',
        'platform_quota_month shares the explicit UTC month-start accounting contract with platform_limits.'),
    'apps/integrations/services.py::readmit_platform_slot#date-extraction:1': (
        '989917787998c0aac4ae197d2d707250c3e001e3ab3264363aa2b428885e7ea6',
        'month comes from platform_limits._month_start and labels the explicit UTC platform quota period.'),
}
GAPS = {}
DEFECTS = {}
