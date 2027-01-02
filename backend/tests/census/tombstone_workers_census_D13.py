"""Fresh-process tombstone proofs for worker and download paths (round 6, held cell 222).

Same contract as `tombstone_cases_census_D13`: the child boots with the real TOMBSTONED_APPS setting before ready(),
against the parent's explicit TEST database. Only the object-storage transport is replaced (a process-local capture
of the uploaded bytes); the worker, claim, finalize, token and audit code are the real product code.
"""
import io
import json
import sys
import zipfile


def export_worker():
    import csv
    from apps.accounts.models import User
    from apps.accounts.pii_access import open_grant
    from apps.audit.models import AuditLog
    from apps.data_export import services, storage
    from apps.data_export.models import DataExportJob
    from apps.events.models import Event
    from tests.census.tombstone_cases_census_D13 import seed
    space, _, event = seed('export-worker')
    actor = User.objects.create_superuser(username='d13-export-worker-root', email='d13-export-worker@example.test',
        display_name='d13 export worker', role=User.Role.SUPERADMIN, access_status=User.AccessStatus.ACTIVE)
    stored = Event.objects.filter(pk=event.pk).values().get()
    uploaded = {}

    def upload(object_key, file_path, content_type='application/zip'):
        with open(file_path, 'rb') as handle:
            uploaded[object_key] = handle.read()

    storage.upload_archive = upload
    storage.delete_object = lambda key: None
    open_grant(actor, space, 'Export of a space whose events app was removed.')  # the archive carries personal data
    job = services.create_export_job(actor, space)
    assert job.status == DataExportJob.Status.PENDING
    finished = services.run_export_job(job.pk)
    assert finished is not None and finished.status == DataExportJob.Status.AVAILABLE, (
        finished and (finished.status, finished.failure_code, finished.failure_detail))
    with zipfile.ZipFile(io.BytesIO(uploaded[job.object_key])) as archive:
        rows = list(csv.DictReader(io.StringIO(archive.read('events/events.csv').decode('utf-8'))))
    assert len(rows) == 1
    assert (rows[0]['title'], rows[0]['registration_requires_approval']) == ('Retained tombstoned workshop', 'true')
    raw, _expires = services.issue_download_token(finished, actor)
    claimed = services.consume_download_token(job.pk, raw)
    assert claimed.pk == job.pk
    try:
        services.consume_download_token(job.pk, raw)
    except services.DownloadTokenError as exc:
        assert str(exc) == 'The download link is invalid, expired, or already used.'
    else:
        raise AssertionError('a download token must be single use')
    actions = list(AuditLog.objects.filter(makerspace=space, action__startswith='data_export.').order_by('pk')
                   .values_list('action', flat=True))
    assert actions == ['data_export.requested', 'data_export.started', 'data_export.completed',
                       'data_export.download_url_issued', 'data_export.downloaded'], actions
    assert Event.objects.filter(pk=event.pk).values().get() == stored
    return {'events': 1, 'status': 'available', 'downloads': 1}


def main():
    configuration = json.load(sys.stdin)
    from django.conf import settings
    assert configuration['database']['NAME']
    settings.DATABASES = {'default': configuration['database']}
    settings.ALLOWED_HOSTS = ['testserver']
    settings.TOMBSTONED_APPS = frozenset({'events', 'event_reimbursements'})
    settings.PII_ENCRYPTION_ENABLED = False
    import django
    django.setup()
    from apps.separability.registry import runtime_active
    from apps.separability.tombstones import app_is_tombstoned
    assert app_is_tombstoned('events') is True and runtime_active('events') is False
    result = {'export_worker': export_worker}[configuration['case']]()
    print('D13TOMBSTONE\t' + json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
