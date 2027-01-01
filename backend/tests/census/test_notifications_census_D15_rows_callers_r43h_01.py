"""Reviewed callers rows of code written after the reading, read on 1 January; AST hashes exclude line locations."""
CALLERS = (
    ('apps/events/venue_fee_notice.py::notify_blocked', 'cf6fefb15af7be46f127e9cd23d7dae6f3de0d9c6ba2404ab13295dcd0ac0edb'),
    ('apps/events/venue_fee_notice.py::notify_stopped', '6901d7179c79ad635b5e7540567f852f814ee4667bcbc9deaa3460640cd1468a'),
    ('apps/events/venue_fee_stopped.py::stop_over_events', '583f2120a854534f9e0e002d86ab44c289de2e30af2882f235a33ac6adbe3ada'),
    ('apps/id_programmes/holder_notices.py::mail_cards', '6f083b07564b23a28be8269452cae308a8e6981a9b913178937cfce8e600340c'),
    ('apps/makerspaces/notifications_capability.py::notify_changed', 'e142d8c4740ec45f35996c793da6e6583688ec7da427e3590f7551eb7e6ae497'),
    ('apps/makerspaces/notifications_guardian.py::notify_ended', '4e3fea3f88ef656d20c5c0e7c24c2353b7d16330eb5406e7280554916e9c0786'),
    ('apps/makerspaces/notifications_lost_found.py::notify_closed_claim', 'af6def14d1b1eb427a898abd2002f5b7d61e7917af1c68cebb31498dede0046e'),
    ('apps/makerspaces/notifications_lost_found.py::notify_declined_claim', '42764a50f5275824b22e6684849770fde241fe81b820fa7ef02f83039e05b286'),
    ('apps/managed_hosting/extra_payments.py::_tell', '6d8bccbcab9c7485a7cfc805f66c8ed4f25be2fe915d8392e53a7ee37b89e300'),
    ('apps/managed_hosting/mismatch_notice.py::_tell_after_deletion', 'd2a8ceb6d7a5b519bfea0c439681b595c290967facb2e47fd4df64fbf5e70c03'),
    ('apps/payments/account_change_mail.py::queue', 'b2ee48745095cf424d0db8c3bf3f944e6135828da07f4a15175dbae1328d4992'),
    ('apps/payments/price_drop/notices.py::notify_settled', 'da72ee518bff5b2b1bdd1356fb26d18122ed77bd29209d2e528e91e9e0182448'),
)
