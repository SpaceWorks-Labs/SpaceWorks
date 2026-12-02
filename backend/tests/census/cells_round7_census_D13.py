"""Round-7 (wave 630) direct proofs for the five held C3 cells round 6 left OPEN (203, 217, 234, 240, 289).

Merged into the cell map by `test_connections_census_D13.py`, additively after the round-6 edges. Every cited test
exists in a new file written this round; none of these tests has been run by the agent (decision 619).
"""
R7 = 'tests/census/test_connections_census_D13_r7_tombstones.py::'
FE = 'frontend/src/'

R7_EDGES = {
    203: {'R7 tombstoned Events through the real report-schedule worker and report download': (
        R7 + 'test_tombstoned_events_schedule_is_skipped_by_the_real_worker_and_its_download_is_refused',)},
    217: {'R7 tombstoned Events through the real backup task and per-space restore task': (
        R7 + 'test_tombstoned_events_rows_travel_through_the_real_backup_task_and_space_restore',)},
    289: {'R7 tombstoned Events through the real tenant-import task wrapper': (
        R7 + 'test_tombstoned_events_rows_travel_through_the_real_import_task_wrapper',)},
    234: {'R7 email-module settings section absent while off, bound to the space while on': (
        FE + 'features/staff/MakerspaceEmailSettings.test.tsx::'
             'has no Email sending settings section while the email module is off, and has it (bound to this space) while on',
        FE + 'features/staff/MakerspaceEmailSettings.test.tsx::'
             "reads the space's own email settings endpoint, sender and recipients, never the platform one")},
    240: {'R7 public combined-calendar page: unpublished/source-off states and phone agenda': (
        FE + 'features/bookings/SpaceDiscoveryCalendar.published.test.tsx::'
             "never queries availability and says it is not published while the space's public availability switch is off",
        FE + 'features/bookings/SpaceDiscoveryCalendar.published.test.tsx::'
             'shows the not-published message, and no bookings, when the server answers with a null availability (source off)')},
}
