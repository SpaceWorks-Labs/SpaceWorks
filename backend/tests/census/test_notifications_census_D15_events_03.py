"""Reviewed event rows added by the join and completeness lanes (INTEGRATE-2). Each has a producer join in
`test_notifications_census_D15_joins_producers_03` and a source descriptor in the notification catalogue."""
EVENTS = (
    ('certifications', 'supervised_session'),
    ('maintenance', 'machine_downtime'),
    ('maintenance', 'work_order_assigned'),
    ('members', 'accepted_awaiting_form'),
    ('members', 'day_pass_sold'),
    ('members', 'details_needed'),
    ('members', 'form_completed'),
    ('members', 'form_reminder'),
    ('members', 'held'),
    ('stock', 'consumable_low'),
    ('stock', 'stock_transfer'),
    ('stock', 'warranty_expiring'),
)
