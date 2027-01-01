"""Reviewed sites rows added at the renewal of 31 December; AST hashes exclude line locations."""
SITES = (
    ('apps/accounts/email_change_mail.py::_dispatch', ('64f549cbb3c1c5610d4dfbf7c4af2122b683f66c80a0d593d351fc40882b21a3', ('apps.integrations.dispatch_outbox.dispatch_email',))),
    ('apps/accounts/security_sign_in_link.py::send', ('8784c0ae9bc61b574685fb40f0edca8192d3b3f475fb7e2a095c48b10abea365', ('apps.integrations.dispatch_outbox.dispatch_email',))),
    ('apps/accounts/walk_in_account_link.py::_mail', ('ae8fb126bfeae4e2c2663d4d80d029f40917cfa0085108b473c3bed0b1e9065d', ('apps.integrations.dispatch_outbox.dispatch_email',))),
    ('apps/accounts/walk_in_contact.py::_mail', ('a5758bfd1df8d1973dc39b434fa8a8650c061bdb5b1a3f5c0e5cd95e6fc13fc1', ('apps.integrations.dispatch_outbox.dispatch_email',))),
    ('apps/events/certificates/batch_notices.py::tell_issuer.send', ('b0ad2dd66b9cb4362801b3a7d13b25e0515f5b8ffae8bb738a0f68bfa0655f56', ('apps.integrations.notification_outbox.emit',))),
    ('apps/hardware_requests/notification_outcomes.py::replay_unmet', ('ad1c0e2f59d3fc8799cac29ec301839adf3aa15ed0ffd7068aae6e52fa71df0c', ('apps.integrations.notification_outbox.emit',))),
    ('apps/hardware_requests/services_return_reminders.py::_remind', ('a03b4e456fc7a97bf68a859bcc47ead85f16e9a5b6e1d38df2b5ae384f6ba71b', ('apps.notifications.emit.emit_notification',))),
    ('apps/id_programmes/invites.py::_claim_invite', ('96c94dad1f6fd5bc16f2f317598b29cc88b5ddccf96908fceda401c66cb60a88', ('apps.integrations.dispatch_outbox.dispatch_email',))),
    ('apps/integrations/mail_outcome.py::send_now', ('11212bc3d36da41173b75decf4ff755e1656e9070666c6f40af2c728bbb3e1fa', ('apps.integrations.dispatch_outbox.dispatch_email',))),
    ('apps/maintenance/repairs/dispatch_sweep.py::_tell_not_sent', ('ab1ccd6158ef9d67d128e062e5e8d232b0a07b47b49df2f2a421c77f8540aa9f', ('apps.notifications.emit.emit_notification',))),
    ('apps/makerspaces/guardian_link.py::send_link', ('f732d3005e3f49e687e4bc31e36ee94edf373ada97e1d56914384ab95aab3547', ('apps.integrations.dispatch_outbox.dispatch_email',))),
    ('apps/makerspaces/notifications_guardian.py::can_be_asked', ('6238d0a0f35a7de942f07c457dfd0c7e5ba4f4df105d2d99e6b8285fa48cc8e6', ('apps.integrations.notification_outbox.emit',))),
    ('apps/operations/reminder_handover.py::deliver', ('f77c8c2a4d5af1ab80f5dcbe38be24f567becf6882598f1af60af8438d7ec865', ('apps.notifications.emit.emit_notification',))),
    ('apps/operations/report_schedule_holders.py::_tell_dropped', ('4211ed7d5d549a590946315f01a8bf827a96b56ea83f2078a9c7ac0d9a01514f', ('apps.notifications.emit.emit_notification',))),
    ('apps/operations/scheduled_skip_notices.py::notify_stocktake_skipped', ('50ac28eb9c1902e4fe1cd6cd3de552a6f6efe70197ff82ddcd263d5a10ccc682', ('apps.notifications.emit.emit_notification',))),
)
