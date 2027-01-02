"""Reviewed D03 reasons for writes that had no certificate in the PostgreSQL proof (read on 2 January)."""

EXEMPTIONS = {
    'apps/card_designs/org_default_home.py::_move::save#1': (
        '984b22993c6d00b72de9d1f4c25ee82fe3f22f11ae04b11b078f4fdb79dfd571',
        'Only rehome reaches it, atomic: the design row is locked by lock_domain_parent and each picture row by the select_for_update loop in rehome before this saves its space; the organization row lock orders two moves.',
    ),
    'apps/card_designs/org_default_home.py::_save_leaving_closed::save#1': (
        'c6a48d09ced484e83f118db0680ae9f75411272a8f4674f1d31fff908e090b79',
        'Only _move calls it, on the design or picture row that rehome already holds FOR UPDATE; it is the same save, named apart so the write tracker can admit the one write a closed or purged space sees.',
    ),
    'apps/operations/management/commands/_showcase_people.py::restrict::save#1': (
        '92184bee6d52c33bc945868a6fba8d1fbea7d238853c1b909c61a0e09b614aa9',
        "Atomic: lock_access_user locks the account's spaces and then the User row FOR UPDATE, and the row it returns is the one changed (showcase seed, mirror of the restrict endpoint).",
    ),
    'apps/operations/management/commands/_showcase_people.py::restore::save#1': (
        'fae234dae426d97039feed04688ee47db7a865c1f27ac3f015550e54182d2a6c',
        'Atomic: lock_access_user locks the User row, the active check is read from that locked row and only a restricted account is written (showcase seed, mirror of the restore endpoint).',
    ),
    'apps/operations/views_report_schedules.py::ReportScheduleListCreateView.create::create#1': (
        '12fd23f0e76b857eb95b2b56ec55150588d4a97358991722defe737016fa1e7f',
        "Not a write of its own: super().create is DRF's delegation, which validates and calls perform_create; the insert and its locks are reviewed at perform_create.",
    ),
}
