"""FIX-955: D04 review of the wall-clock logic added to ``managed_hosting/online.py`` (REVIEW-DEEPUX 9).

``_marker_live`` / ``_claim`` / ``start_checkout`` compare ``time.time()`` with a 120 s ``PENDING_TTL`` (a crashed
starter's marker is taken over after the TTL). The D04 inventory keys on calendar/deadline vocabulary
(``now``, ``timedelta``, ``due``, ...) and ``time.time()`` is none of it, so these functions are NOT inventory
operations and there is no operation to pin: a row here would be an unknown key and fail
``test_inventory_has_no_unknown_changed_or_retired_operations``. The proof is therefore executable instead:
``tests/managed_hosting/test_fix955_marker_ttl.py`` pins the exact TTL boundary (live strictly before 120 s, taken
over at 120 s), and ``tests/census/test_fix955_online_clock_census.py`` fails if the inventory ever starts listing
these functions without a reviewed row, so the review cannot silently lapse.
"""
GAPS = {}
