"""Fresh-process tombstone proofs against the parent's explicit TEST database.

The runtime registry freezes at Django startup. Changing a setting in a live test
does not tombstone that app; a child boots with the real setting before ready().
"""
from datetime import timedelta
import json
import sys


def seed(label):
    from django.utils import timezone
    from apps.events.models import Event
    from tests.data_export.portable_helpers import make_space, make_user
    space, user = make_space("d13-tombstone-" + label), make_user("d13-tombstone-" + label)
    # Stored source configuration survives a deployment removing the runtime app.
    space.enabled_modules = sorted(set(space.enabled_modules) | {"events", "reports"})
    space.save(update_fields=["enabled_modules"])
    start = timezone.now() + timedelta(days=2)
    event = Event.objects.create(makerspace=space, title="Retained tombstoned workshop",
        starts_at=start, ends_at=start + timedelta(hours=1), registration_requires_approval=True)
    return space, user, event


def backup():
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from apps.backup.archive_payload import _tenant_payload
    from apps.events.models import Event
    space, _, event = seed("backup")
    stored = Event.objects.filter(pk=event.pk).values().get()
    with TemporaryDirectory(prefix="d13-tombstone-backup-") as temporary:
        target = Path(temporary) / "tenant"
        _tenant_payload(space.pk, target)
        records = json.loads((target / "events_event.json").read_text(encoding="utf-8"))
    assert len(records) == 1
    assert (records[0]["pk"], records[0]["fields"]["title"], records[0]["fields"]["registration_requires_approval"]) == (
        event.pk, "Retained tombstoned workshop", True)
    assert Event.objects.filter(pk=event.pk).values().get() == stored
    return {"events": 1, "title": records[0]["fields"]["title"]}


def export():
    from apps.events.models import Event
    from tests.data_export.portable_helpers import archive_files, csv_rows, make_job
    space, user, event = seed("export")
    stored = Event.objects.filter(pk=event.pk).values().get()
    files, _, _ = archive_files(make_job(space, user, fidelity="REDACTED"))
    rows = csv_rows(files, "events/events.csv")
    assert len(rows) == 1
    # The archive's csv_value contract uses lowercase JSON booleans.
    assert (rows[0]["title"], rows[0]["registration_requires_approval"]) == ("Retained tombstoned workshop", "true")
    assert Event.objects.filter(pk=event.pk).values().get() == stored
    return {"events": 1, "title": rows[0]["title"]}


def portable_import():
    from apps.events.models import Event, EventRegistration
    from apps.makerspaces.models import MakerspaceMembership
    from apps.tenant_migration.materialization import materialize_tenant
    from tests.data_export.portable_helpers import make_space, make_user
    from tests.encryption.conftest import enabled_encryption
    from tests.tenant_migration.materialization_helpers import portable_import_case
    with enabled_encryption():
        source, user = make_space("d13-tombstone-import"), make_user("d13-tombstone-import")
        with portable_import_case(source, user) as case:
            case.decide_walk_in(user)
            result = materialize_tenant(case.root, case.job, case.carried,
                target_identity={"name": "D13 imported", "slug": "d13-tombstone-imported"}, batch_size=2)
        events = Event.objects.filter(makerspace_id=result.target_makerspace_id)
        assert events.count() == 1
        event = events.get()
        assert (event.title, event.registration_requires_approval) == ("Portable workshop", True)
        assert EventRegistration.objects.filter(event=event).count() == 1
        assert MakerspaceMembership.staff_tracks.filter(makerspace_id=result.target_makerspace_id).count() == 0
    return {"events": 1, "title": "Portable workshop", "staff_tracks": 0}


def analytics():
    from django.urls import reverse
    from apps.events.models import Event
    from apps.operations.report_registry import REPORT_REGISTRY, TOMBSTONED_REPORT_KEYS
    from tests.return_helpers import authenticated_client, make_member
    space, _, event = seed("analytics")
    actor = make_member("d13-tombstone-report-manager", space)
    stored = Event.objects.filter(pk=event.pk).values().get()
    # INVARIANTS: retained event rows survive, runtime report definitions disappear.
    # A removed definition has ReportNotFound's contract, not a live source gate's.
    assert "event-attendance" in TOMBSTONED_REPORT_KEYS
    assert "event-attendance" not in REPORT_REGISTRY
    response = authenticated_client(actor).get(reverse("analytics-generic", args=[space.pk, "event-attendance"]))
    assert (response.status_code, str(response.data["code"])) == (404, "report_not_found")
    assert set(response.data) == {"detail", "code"}
    assert Event.objects.filter(pk=event.pk).values().get() == stored
    return {"status": 404, "code": "report_not_found", "events": 1}


def main():
    configuration = json.load(sys.stdin)
    from django.conf import settings
    # Applied BEFORE setup: no fallback to a deployment/dev database is possible.
    assert configuration["database"]["NAME"]
    settings.DATABASES = {"default": configuration["database"]}
    settings.ALLOWED_HOSTS = ["testserver"]
    settings.TOMBSTONED_APPS = frozenset({"events", "event_reimbursements"})
    settings.PII_ENCRYPTION_ENABLED = False
    import django
    django.setup()
    from apps.separability.registry import runtime_active
    from apps.separability.tombstones import app_is_tombstoned
    assert app_is_tombstoned("events") is True and runtime_active("events") is False
    result = {"backup": backup, "export": export, "import": portable_import, "analytics": analytics}[configuration["case"]]()
    print("D13TOMBSTONE\t" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
