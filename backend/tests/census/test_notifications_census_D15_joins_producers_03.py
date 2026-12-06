"""Frozen producer joins for the events the join and completeness lanes added (INTEGRATE-2): the join-order notices share the
member-notice producers; the rest have one producer each (COMP-1 notice_wiring, JOIN-C member_answers)."""
PRODUCERS = (
    (('certifications', 'supervised_session'), ('apps/operations/notice_wiring.py::notify_supervised_session',)),
    (('maintenance', 'machine_downtime'), ('apps/operations/notice_wiring.py::notify_machine_downtime',)),
    (('maintenance', 'work_order_assigned'), ('apps/operations/notice_wiring.py::notify_work_order_assigned',)),
    (('members', 'accepted_awaiting_form'), ('apps/makerspaces/notifications_p2_members.py::notify_invitation', 'apps/makerspaces/notifications_p2_members.py::notify_member', 'apps/makerspaces/notifications_p2_members.py::notify_request')),
    (('members', 'day_pass_sold'), ('apps/operations/notice_wiring.py::notify_day_pass_sold',)),
    (('members', 'details_needed'), ('apps/member_answers/notifications.py::notify_needed',)),
    (('members', 'form_completed'), ('apps/makerspaces/notifications_p2_members.py::notify_invitation', 'apps/makerspaces/notifications_p2_members.py::notify_member', 'apps/makerspaces/notifications_p2_members.py::notify_request')),
    (('members', 'form_reminder'), ('apps/makerspaces/notifications_p2_members.py::notify_invitation', 'apps/makerspaces/notifications_p2_members.py::notify_member', 'apps/makerspaces/notifications_p2_members.py::notify_request')),
    (('members', 'held'), ('apps/makerspaces/notifications_p2_members.py::notify_invitation', 'apps/makerspaces/notifications_p2_members.py::notify_member', 'apps/makerspaces/notifications_p2_members.py::notify_request')),
    (('stock', 'consumable_low'), ('apps/operations/notice_wiring.py::notify_consumable_low',)),
    (('stock', 'stock_transfer'), ('apps/operations/notice_wiring.py::notify_stock_transfer',)),
    (('stock', 'warranty_expiring'), ('apps/operations/notice_wiring.py::notify_warranty_expiring',)),
)
