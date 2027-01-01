"""Reviewed sites rows of code written after the reading, read on 1 January; AST hashes exclude line locations."""
SITES = (
    ('apps/devices/printer_review_notice.py::notify_parked', ('101f2164515b9a458a95d5a039011ad5409c21a465a5bb95956b8427c53ef3b5', ('apps.notifications.emit.emit_notification',))),
    ('apps/events/venue_fee_notice.py::_send', ('2cd920c319d09bb9f9253be7569a92ab82c96a8b59284ec6fb54db3b50dc62b6', ('apps.notifications.emit.emit_notification',))),
    ('apps/events/venue_fee_notice.py::notify_stopped_many', ('dfc340d83a171c6ea6278b1ada0165a0a28e034041a0fce6f1ee984b3df4742b', ('apps.notifications.emit.emit_notification',))),
    ('apps/id_programmes/holder_notices.py::tell_accounts.one', ('caea0a3de8570e75a7bb1c4777fe4b2bf14a7e51cd19edb7af074d14a9d06e2a', ('apps.integrations.notification_outbox.emit',))),
    ('apps/makerspaces/notifications_guardian.py::mail_ended', ('1a8fecb04fedbe7829a1b441bc20ed4e181d307e26d1ea8faa8a30c4b38fae73', ('apps.integrations.dispatch_outbox.dispatch_email',))),
    ('apps/payments/account_change_mail.py::_queue_space', ('4a8a579f0f64adfe3b56476806df9077f7b97dae5e8a4623a3bd86ad3a934e81', ('apps.integrations.platform_mail_intents.queue',))),
)
