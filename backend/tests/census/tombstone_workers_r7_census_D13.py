"""Fresh-process tombstone proofs for held cells 203, 217 and 289 (round 7, wave 630).

Same contract as `tombstone_cases_census_D13` / `tombstone_workers_census_D13`: the child boots with the real
TOMBSTONED_APPS setting before ready(), against the parent's explicit TEST database. The task wrappers and the
services behind them are the real product code. Only external seams are replaced, each exactly as the existing
tests do: the age keys come from the parent, and `import_staging.decrypted_archive` hands back the already-built
portable archive root (the age-decryption step itself is not what is under test).
"""
from contextlib import nullcontext
import json
import sys
import tempfile
from pathlib import Path


def analytics_worker_and_download():
    from datetime import timedelta
    from django.urls import reverse
    from django.utils import timezone
    from apps.audit.models import AuditLog
    from apps.events.models import Event
    from apps.operations.models import ReportSchedule
    from apps.operations.report_registry import REPORT_REGISTRY, TOMBSTONED_REPORT_KEYS
    from apps.operations.tasks_report_schedules import run_report_schedules_task
    from tests.census.tombstone_cases_census_D13 import seed
    from tests.return_helpers import authenticated_client, make_member
    space, _, event = seed('analytics-worker')
    manager = make_member('d13-tombstone-analytics-manager', space)
    stored = Event.objects.filter(pk=event.pk).values().get()
    assert 'event-attendance' in TOMBSTONED_REPORT_KEYS and 'event-attendance' not in REPORT_REGISTRY
    schedule = ReportSchedule.objects.create(
        makerspace=space, created_by=manager, report_key='event-attendance',
        cadence=ReportSchedule.Cadence.DAILY, next_run_at=timezone.now() - timedelta(minutes=5),
        recipient_emails=['external@example.test'])
    counts = run_report_schedules_task()
    assert counts == {'delivered': 0, 'failed': 0, 'skipped': 1}, counts
    skipped = list(AuditLog.objects.filter(makerspace=space, action='report_schedule.skipped')
                   .values_list('meta', flat=True))
    assert len(skipped) == 1 and skipped[0]['reason'] == 'report_unavailable' and skipped[0]['schedule_id'] == schedule.pk
    assert not schedule.deliveries.exists()
    response = authenticated_client(manager).get(reverse('report-export', args=[space.pk, 'event-attendance']))
    assert response.status_code == 404, (response.status_code, getattr(response, 'data', None))
    assert str(response.data['code']) == 'report_not_found'
    assert Event.objects.filter(pk=event.pk).values().get() == stored
    assert ReportSchedule.objects.filter(pk=schedule.pk).exists()
    return {'skipped': 1, 'deliveries': 0, 'download': 404, 'events': 1}


def _install_producer_capability(directory):
    """The same capability marker `tests/backup/conftest.py` installs for every backup test."""
    from django.conf import settings
    from apps.backup import producer_capability
    root = Path(directory)
    scripts = root / 'scripts'
    scripts.mkdir()
    for name in producer_capability.PRIVILEGED_SCRIPT_NAMES:
        (scripts / name).parent.mkdir(parents=True, exist_ok=True)
        (scripts / name).write_bytes(f'installed:{name}\n'.encode('ascii'))
    entrypoint = root / 'spaceworks_entrypoint.py'
    entrypoint.write_bytes(b'installed common entrypoint\n')
    migrations = root / 'installed-apps' / 'backup' / 'migrations'
    migrations.mkdir(parents=True)
    (migrations / '0001_initial.py').write_bytes(b'installed migration\n')
    payload = producer_capability.capability_marker_payload(
        script_paths={name: scripts / name for name in producer_capability.PRIVILEGED_SCRIPT_NAMES},
        entrypoint_path=entrypoint, verification_public_key=settings.BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY,
        migrations_root=migrations.parents[1])
    marker = root / 'producer-capability.json'
    marker.write_text(json.dumps(payload), encoding='utf-8')
    marker.chmod(0o444)
    settings.BACKUP_PRODUCER_CAPABILITY_MARKER_PATH = str(marker)
    settings.BACKUP_PRODUCER_PRIVILEGED_SCRIPTS_DIR = str(scripts)
    settings.BACKUP_PRODUCER_ENTRYPOINT_PATH = str(entrypoint)
    settings.BACKUP_PRODUCER_MIGRATIONS_DIR = str(migrations.parents[1])
    producer_capability._assert_trusted_file = lambda _path: None


def backup_task_and_restore(configuration):
    from django.conf import settings
    from apps.accounts.models import User
    from apps.audit.models import AuditLog
    from apps.backup import tasks_space_restore
    from apps.backup.models import BackupArchive, MakerspaceRestoreOperation as Op
    from apps.backup.services import create_archive
    from apps.backup.space_restore_services import confirm_restore, request_restore
    from apps.backup.tasks import run_backup_archive_task
    from apps.backup.tasks_space_restore import run_space_restore_apply_task, run_space_restore_preview_task
    from apps.events.models import Event
    from tests.backup.space_restore_helpers import make_user, seed_space
    from tests.encryption.conftest import enabled_encryption
    age = configuration['age']
    settings.BACKUP_AGE_RECIPIENT = age['platform']
    settings.TENANT_MIGRATION_AGE_RECIPIENT = age['server']
    settings.TENANT_MIGRATION_AGE_IDENTITY_FILE = age['identity']
    settings.BACKUP_OPS_DIR = age['ops']
    settings.BACKUP_PRESIGN_DRAIN_SECONDS = 0
    settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS = 0
    tasks_space_restore._dispatch = lambda task, op: None
    with tempfile.TemporaryDirectory(prefix='d13-r7-capability-') as capability, enabled_encryption():
        _install_producer_capability(capability)
        root = User.objects.create_superuser('d13-r7-restore-root', email='d13-r7-root@example.test', password='x' * 20)
        member = make_user('d13-r7-restore-member')
        from apps.backup import storage
        client = storage.client()  # the isolated MinIO may not carry the public bucket; make it as createbuckets does
        try:
            client.create_bucket(Bucket=settings.PUBLIC_IMAGE_BUCKET)
        except client.exceptions.BucketAlreadyOwnedByYou:
            pass
        client.put_bucket_versioning(Bucket=settings.PUBLIC_IMAGE_BUCKET,
                                     VersioningConfiguration={'Status': 'Enabled'})
        space, _request = seed_space('d13-r7-restore', member)
        event = Event.objects.get(makerspace=space)
        original = Event.objects.filter(pk=event.pk).values().get()
        archive = create_archive(root, scope='makerspace', makerspace=space)
        assert run_backup_archive_task(archive.pk) is True
        archive.refresh_from_db()
        assert archive.status == BackupArchive.Status.AVAILABLE, (archive.status, archive.failure_detail)
        assert archive.manifest['server_restorable'] is True
        Event.objects.filter(pk=event.pk).update(title='Drifted after the backup')
        operation = request_restore(root, space, archive)
        assert run_space_restore_preview_task(operation.pk) is True
        operation.refresh_from_db()
        assert operation.preview['blocked'] is False, operation.preview
        confirm_restore(root, Op.objects.get(pk=operation.pk), space.slug)
        assert run_space_restore_apply_task(operation.pk) is True
        operation.refresh_from_db()
        assert operation.stage == 'completed', (operation.stage, operation.error_code, operation.error_detail)
        restored = Event.objects.filter(pk=event.pk).values().get()
        assert restored['title'] == original['title'] == 'Workshop'
        assert restored['registration_requires_approval'] == original['registration_requires_approval']
        actions = set(AuditLog.objects.filter(makerspace=space, action__startswith='backup.space_restore')
                      .values_list('action', flat=True))
        assert {'backup.space_restore_requested', 'backup.space_restore_confirmed',
                'backup.space_restore_completed'} <= actions, actions
    return {'archive': 'available', 'restore': 'completed', 'title': 'Workshop'}


def import_task_wrapper():
    from apps.audit.models import AuditLog
    from apps.events.models import Event, EventRegistration
    from apps.makerspaces.models import MakerspaceMembership
    from apps.tenant_migration.models import TenantImportJob
    from apps.tenant_migration.services_import_job import claim_import_job
    from apps.tenant_migration.tasks import run_import_job_task
    from tests.data_export.portable_helpers import make_space, make_user
    from tests.encryption.conftest import enabled_encryption
    from tests.tenant_migration.materialization_helpers import portable_import_case
    from tests.tenant_migration.protocol_helpers import superadmin
    import apps.tenant_migration.import_staging as staging
    with enabled_encryption():
        source, user = make_space('d13-r7-import'), make_user('d13-r7-import')
        actor = superadmin('d13-r7-import')
        with portable_import_case(source, user) as case:
            case.decide_walk_in(user)
            source_event = Event.objects.filter(pk=case.event.pk).values().get()
            claim_import_job(actor=actor, job=case.job, target_identity={'slug': 'd13-r7-imported'})
            staging.decrypted_archive = lambda _path: nullcontext((case.root, case.carried))
            finished = run_import_job_task(case.job.pk, actor.pk, {'slug': 'd13-r7-imported'})
            assert finished.status == TenantImportJob.Status.COMPLETED, (finished.status, finished.failure_code,
                                                                          finished.failure_detail)
            target = finished.target_makerspace_id
            events = Event.objects.filter(makerspace_id=target)
            assert events.count() == 1
            imported = events.get()
            assert (imported.title, imported.registration_requires_approval) == ('Portable workshop', True)
            assert EventRegistration.objects.filter(event=imported).count() == 1
            assert MakerspaceMembership.staff_tracks.filter(makerspace_id=target).count() == 0
            assert AuditLog.objects.filter(action='tenant_migration.import_completed').count() == 1
            assert Event.objects.filter(pk=case.event.pk).values().get() == source_event
    return {'status': 'completed', 'events': 1, 'staff_tracks': 0}


def main():
    configuration = json.load(sys.stdin)
    from django.conf import settings
    assert configuration['database']['NAME']
    settings.DATABASES = {'default': configuration['database']}
    settings.ALLOWED_HOSTS = ['testserver']
    settings.TOMBSTONED_APPS = frozenset({'events', 'event_reimbursements'})
    settings.PII_ENCRYPTION_ENABLED = False
    settings.CELERY_TASK_ALWAYS_EAGER = True
    # The parent suite's keys: the audit scope key in the test database is wrapped with the parent's master key.
    settings.AUDIT_MAC_MASTER_KEY = configuration['keys']['audit_mac']
    settings.BACKUP_ARCHIVE_SIGNING_PRIVATE_KEY = configuration['keys']['signing_private']
    settings.BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY = configuration['keys']['signing_public']
    import django
    django.setup()
    from apps.separability.registry import runtime_active
    from apps.separability.tombstones import app_is_tombstoned
    assert app_is_tombstoned('events') is True and runtime_active('events') is False
    case = configuration['case']
    cases = {'analytics': analytics_worker_and_download, 'import': import_task_wrapper,
             'backup': lambda: backup_task_and_restore(configuration)}
    print('D13TOMBSTONE\t' + json.dumps(cases[case](), sort_keys=True))


if __name__ == '__main__':
    main()
