"""Reviewed owner-first routes of the switch matrix (owner decision 677, 2026-11-18).

These routes resolve OWNER standing before any switch (decisions 520, 525, 534): a caller who does not own the addressed
row gets the same concealed answer whether the module is on or off, so the switch never leaks to a non-owner. The crawl
behind `switch_matrix_snapshot.json` is such a non-owner, so for these routes the snapshot records the concealed answer in
every state instead of `module_disabled`. The owner's own `module_disabled` is proved with real rows by the route tests
(tests/events/test_ticketing_switch_policies_cx11a.py and the cx11b g1 / g4 owner-object suites).

The list is closed: `test_switch_matrix_contract` pins its size and refuses any route not listed here whose module-off
answer is not a switch refusal, so the exemption cannot grow silently.
"""

_NOT_FOUND = (404, "not_found", None)
_MEMBERSHIP = (403, "membership_required", None)
_ORDERS = "/api/v1/member/makerspaces/<int:makerspace_id>/orders/<int:order_id>"
_REGS = "/api/v1/member/makerspaces/<int:makerspace_id>/event-registrations/<int:pk>"
_INBOX = "/api/v1/notifications/inbox/<int:makerspace_id>/<int:pk>"
_OWN_DATA = "/api/v1/member/makerspaces/<int:makerspace_id>/account/exports"
_MINE = "/api/v1/public/<slug:makerspace_slug>/my-bookings/<uuid:public_token>"

# route -> (module, concealed non-owner answer in every switch state, deciding decision)
OWNER_FIRST = {
    f"GET {_ORDERS}/": ("events", _NOT_FOUND, 534),
    f"POST {_ORDERS}/attendees/": ("events", _NOT_FOUND, 534),
    f"POST {_ORDERS}/cancel/": ("events", _NOT_FOUND, 534),
    f"POST {_ORDERS}/chase/": ("events", _NOT_FOUND, 534),
    f"POST {_ORDERS}/seats/<int:seat_id>/claim/": ("events", _NOT_FOUND, 534),
    f"GET {_ORDERS}/seats/<int:seat_id>/claim/": ("events", _NOT_FOUND, 534),
    f"POST {_REGS}/change-type/": ("events", _NOT_FOUND, 534),
    f"POST {_REGS}/transfer/": ("events", _NOT_FOUND, 534),
    "POST /api/v1/member/makerspaces/<int:makerspace_id>/loans/<int:pk>/renew": ("membership", _NOT_FOUND, 520),
    f"POST {_INBOX}/read": ("notifications", _NOT_FOUND, 525),
    f"POST {_INBOX}/archive": ("notifications", _NOT_FOUND, 525),
    f"POST {_INBOX}/restore": ("notifications", _NOT_FOUND, 525),
    f"GET {_MINE}/pass.pdf": ("bookings", _MEMBERSHIP, 534),
    f"GET {_MINE}/confirmation/": ("bookings", _MEMBERSHIP, 534),
    f"GET {_MINE}/confirmation.png": ("bookings", _MEMBERSHIP, 534),
    f"GET {_MINE}/calendar.ics": ("bookings", _MEMBERSHIP, 534),
    f"POST {_MINE}/cancel/": ("bookings", _MEMBERSHIP, 534),
    f"POST {_MINE}/checkout/": ("bookings", _MEMBERSHIP, 534),
    f"POST {_MINE}/reschedule/": ("bookings", _MEMBERSHIP, 534),
    f"POST {_MINE}/rotate-checkin/": ("bookings", _MEMBERSHIP, 534),
    # Decision 2362: a person's own export. Only somebody who has, or had, a membership here meets the switches
    # (`tests/data_export/test_own_data_2362.py`); for everybody else the space holds nothing.
    f"GET {_OWN_DATA}": ("membership", _NOT_FOUND, 2362),
    f"GET {_OWN_DATA}/<uuid:job_id>": ("membership", _NOT_FOUND, 2362),
    f"POST {_OWN_DATA}": ("membership", _NOT_FOUND, 2362),
    f"POST {_OWN_DATA}/<uuid:job_id>/download": ("membership", _NOT_FOUND, 2362),
}
OWNER_FIRST_COUNT = 24
