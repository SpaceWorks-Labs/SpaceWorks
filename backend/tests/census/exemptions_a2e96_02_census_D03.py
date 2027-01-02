"""Reviewed D03 reasons for purge, pause and import writes added since the renewal (read on 2 January)."""

EXEMPTIONS = {
    'apps/makerspaces/purge_row_locks.py::_clear_links_to_purged_rows::update#1': (
        'dfb4871d9058c67724f82f37dfbe81fcf15ca1e0e1e1413f4af41f4452b04505',
        "Purge only, atomic under the space's row lock: lock_booking_parents and lock_tenant_child_rows hold the room and purchase rows FOR UPDATE, and the update sets constant NULL links on rows the same transaction deletes.",
    ),
    'apps/space_controls/services_access.py::suspend::save#1': (
        '88d84a74ba81111076321a4d3f87f7960de43f32aba9a10d0c48d168af4a68c6',
        'locked_space returns the makerspace row read FOR UPDATE; suspend needs it active and unsuspend needs it suspended, each tested on that row, so two at once run one after the other and the state row follows under its own lock.',
    ),
    'apps/tenant_migration/object_import.py::mark_never_uploaded::get_or_create#1': (
        'd90742895468abf8df0237f0d9bf43206be48f49da7bed23a0e4cb1be8dc566b',
        "Called only inside materialization's transaction with the import job row locked; the target space and its photos are created there and not yet visible to anyone else, and the state row is one per photo.",
    ),
}
