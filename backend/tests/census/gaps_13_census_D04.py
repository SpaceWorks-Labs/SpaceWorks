"""Frozen missing behavioral proofs for operations added after gaps_12 (round 9); these entries are NOT product defects."""
GAPS = {
    'apps/makerspaces/member_card_views.py::MemberCardPhotoView.delete': ('eee154933a94945e4cd98b5c0e5093dbf3da0f6673d126ebf9957adbc3f123b8', 'CENSUS-D04-PROOF-2780', 'No executable DST/month/year boundary adapter; signals: call:now.'),
    'apps/space_controls/schedule_mail.py::_send_reminder_locked': ('400a36a46a24d26678bf0029872d0bd400fc4b51f7b489f7945e84ec69a1be71', 'CENSUS-D04-PROOF-2781', 'No executable DST/month/year boundary adapter; signals: name.'),
    'apps/operations/schedule_loans.py::loan_rows': ('758a78c7f067b69069f1940869c2f39c8e50666637f11893d20b5f9e3005872f', 'CENSUS-D04-PROOF-2782', 'No executable DST/month/year boundary adapter; signals: query:due_at__gte, query:due_at__lt, query:return_due_at__gte, query:return_due_at__lt, temporal-comparison.'),
    'apps/operations/schedule_loans.py::build_schedule_with_loans': ('cc8fccd0976c78def0edb99648d45fde20193920d3f3d15980359545544ceb2a', 'CENSUS-D04-PROOF-2783', 'No executable DST/month/year boundary adapter; signals: call:now, name.'),
}
