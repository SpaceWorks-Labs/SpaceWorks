"""INTEGRATE-3 reviewed static exemptions (decision 627): each reason was checked against the pinned expression in the current source."""
EXEMPTIONS = {
    'apps/makerspaces/lost_found_views.py::StaffItemListView.post#date-extraction:1': ('042e67ad7a523df08d9259607ada87057074fb2326a4616f8203b7719d4e016a',
        "Defaults the found-on day to local_now(space).date(): the canonical makerspaces.local_time clock for THIS space, so the date is the space's own local day (the row's found_on is a calendar date, not an instant)."),
    'apps/makerspaces/membership_freeze_services.py::_resume_instant#date-extraction:1': ('042e67ad7a523df08d9259607ada87057074fb2326a4616f8203b7719d4e016a',
        "today = local_now(space).date() is the space's own local day; the resume day is compared with it and converted back to an instant through local_day_bounds(space, day)[0], so the pause starts and ends at the space's local midnight."),
    'apps/makerspaces/public_page_live_counts.py::month_bounds#calendar-bypass:1': ('3673f219f211e9f2a66d60029bc66fa224c328e90b548f25d11a2e6f1faa6fce',
        "Legacy fallback branch taken only when no space is passed (deployment zone); the single product caller public_page_derived.month_event_count passes the space and takes the space-local branch (to_local + local_day_bounds). The positional form is kept for the existing wrap-the-year test."),
}
GAPS = {}
DEFECTS = {}
