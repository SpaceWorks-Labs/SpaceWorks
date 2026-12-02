"""Explicit static D04 exceptions, source defects, and unresolved review obligations."""
EXEMPTIONS = {
    'apps/inventory/availability_stock.py::observe_stock#date-extraction:1': ('4bee49ca143bad08c73cf8fd2b6143b7d6ec6b5be7e0686b69a040d1b4edec20',
        'Stock observations use the owning makerspace calendar through canonical to_local before deriving the daily snapshot key.'),
    'apps/inventory/public_expected_back.py::expected_back_on#date-extraction:1': ('788b7c6dce310a05d745e1b9f378325885c5a943f8e30fedf6c77f20b52021c4',
        'The earliest scoped loan due instant is converted through canonical to_local with the product makerspace before public date projection.'),
    'apps/inventory/public_stats_hardware.py::_current_month_window#date-extraction:1': ('13dcd4104eb75fdafd3efd8d85358f4bf3a69ef97974e6688d125121d5ea088e',
        'Canonical to_local selects the owning makerspace month; local_day_bounds resolves both month edges including DST changes.'),
    'apps/presence/public_feed.py::calendar_events#date-extraction:1': ('9dea255c8f29cdfeb7b82eb41ce9d1eab3e6fc256e48230b18cac1be5606f6e6',
        'The default calendar month is derived through canonical to_local for the owning space; both query edges use local_day_bounds.'),
    'apps/payments/donations/pledges.py::create_pledge#date-extraction:1': ('ca569ed447d233b728f74469ccffe6f1efae6917dfb2f87230b1608310468ffe',
        'The pledge start is clamped against the fundraising makerspace current day via canonical to_local, independent of the deployment timezone.'),
    'apps/payments/donations/pledges.py::change_pledge#date-extraction:1': ('d2b6d43c216dce9bb016ac5c31028b028f3839785b62f599fc351d06e56336ea',
        'A resumed locked pledge skips paused periods against its own makerspace day via canonical to_local; no missed period is back-charged.'),
    'apps/payments/donations/tasks.py::_local_candidates#date-extraction:1': ('9dea255c8f29cdfeb7b82eb41ce9d1eab3e6fc256e48230b18cac1be5606f6e6',
        'One aware instant is converted through canonical to_local per eligible tenant; each grouped local day travels with its bounded candidate IDs.'),
    'apps/payments/donations/tax_receipts.py::clean_request#date-extraction:1': ('ca569ed447d233b728f74469ccffe6f1efae6917dfb2f87230b1608310468ffe',
        'Current receipt eligibility and exemptions use the fundraising makerspace day via canonical to_local before accepting tax details.'),
    'apps/payments/donations/tax_receipts.py::freeze#date-extraction:1': ('86a68f17c0e63056b20d22ca9ed70e036e5c541da02c6de1bec522d8b16e6f59',
        'The immutable received_on date comes from the paid instant converted through canonical to_local for the locked fundraising makerspace.'),
    'apps/payments/donations/views_public.py::DonationPageView.get#date-extraction:1': ('ca569ed447d233b728f74469ccffe6f1efae6917dfb2f87230b1608310468ffe',
        'Public receipt eligibility and exemption projection use the fundraising makerspace current day through canonical to_local.'),
    'apps/payments/donations/wall.py::live_sponsors#date-extraction:1': ('ca569ed447d233b728f74469ccffe6f1efae6917dfb2f87230b1608310468ffe',
        'Sponsor start and end dates are evaluated on the owning makerspace day through canonical to_local before applying the publication filters.'),
}
GAPS = {
}
DEFECTS = {
    'apps/forms_schema/profile_fields.py::normalize_dob#naive-clock:1': ('dbe02bdc943162377fff9f3d894f8127c35109ee7f06358fa117498faacbddd1', 'CENSUS-D04-2', 'Host date.today() validates a profile birth date without the owning calendar.'),
}
