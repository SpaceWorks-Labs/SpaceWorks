"""Reviewed D03 reasons for three writes added after the last renewal (read on 1 January)."""

EXEMPTIONS = {
    'apps/devices/tagout_hold.py::_queue_stop::create#1': (
        '98d6c01d3f0cd4998bf55b4ef691a44c1d7b7bab6545bfc709328f97a7cf105a',
        'Only hold_machine calls it, under the makerspace row write lock (tag_out and the safety sweep both take it), so its own-stop-since check and the insert cannot interleave.',
    ),
    'apps/events/venue_fee_stopped.py::resume_moved_events::update#1': (
        'c3110d20884b17b3f5cd545ecc8d9ec71582fb3f09ab1c5e2728b7978d11b2fe',
        'The makerspace row is write-locked first and one UPDATE re-applies its own filter (marked by this module, event moved), so a second pass matches nothing.',
    ),
    'apps/events/venue_fee_stopped.py::_mark::update#1': (
        '8b536e5ef15a2466cc37f35db3a8f1378960b4aba88912159f58eb5def5be367',
        'Its one caller stop_over_events holds the makerspace row write lock and the fee rows FOR UPDATE, and the marked ids come from that locked read.',
    ),
}
