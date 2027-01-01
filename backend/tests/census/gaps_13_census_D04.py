"""Frozen missing behavioral proofs for operations added after gaps_12 (round 9); these entries are NOT product defects."""
GAPS = {
    'apps/space_controls/schedule_mail.py::_send_reminder_locked': ('135c3a7e245d8605149edf2fce172a93eda82c5a9e0aa7e0f35b302a4df21548', 'CENSUS-D04-PROOF-2781', 'No executable DST/month/year boundary adapter; signals: name.'),
    'apps/operations/schedule_loans.py::loan_rows': ('f98ab99fc881f0aa46763b5a805e8c9fe2f242d227af28521341bbb422edd909', 'CENSUS-D04-PROOF-2782', 'No executable DST/month/year boundary adapter; signals: query:due_at__gte, query:due_at__lt, query:return_due_at__gte, query:return_due_at__lt, temporal-comparison.'),
    'apps/operations/schedule_loans.py::build_schedule_with_loans': ('1e9d0bbe74a629bf6e4e8fc0a96b951543d7e35ae00a17b672be10a8877e0a8b', 'CENSUS-D04-PROOF-2783', 'No executable DST/month/year boundary adapter; signals: call:now, name.'),
    'beat::apps.admin_api.tasks.purge_expired_import_payloads': ('022a1692159eed1fca7d87880e6160734ba81d7c5a350807b28a40bc5f503cce', 'CENSUS-D04-PROOF-176622', 'No executable DST/month/year boundary adapter; signals: beat.'),
    'beat::apps.tenant_migration.tasks.sweep_tenant_migration_artifacts_task': ('2689b5b115e58c9776879de8090e5e05182cd02cbb2f1a044fea0af552a01fad', 'CENSUS-D04-PROOF-176623', 'No executable DST/month/year boundary adapter; signals: beat.'),
    'apps/tenant_migration/import_job_cleanup.py::_finish_expired_job': ('9426cc466b0c470af966476f84239b50ccaf6961b36834895eef183d91df962d', 'CENSUS-D04-PROOF-176624', 'Executable boundary case in round11_qz_05; signals: name, temporal-comparison.'),
}
