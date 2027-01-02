"""Speakers assigned before 1.0.0 keep check-in until their event ends (decision 2254).

Before the speaker entitlement source existed, assigning a speaker wrote only the grant's
permission union, and authority reads entitlements. Safe to run twice: a speaker that already
has a speaker source, live or revoked, is skipped. A revoked grant stays revoked.
"""
from django.db import migrations
from django.utils import timezone


def give_speakers_their_source(apps, schema_editor):
    alias = schema_editor.connection.alias
    Speaker = apps.get_model("events", "EventSpeaker")
    Grant = apps.get_model("events", "EventStaffGrant")
    Entitlement = apps.get_model("events", "EventGrantEntitlement")
    now = timezone.now()
    speakers = (Speaker.objects.using(alias)
                .filter(removed_at__isnull=True, user__isnull=False, grants_check_in=True, event__ends_at__gt=now)
                .exclude(event__status="cancelled").order_by("pk"))
    for speaker in speakers.iterator(chunk_size=500):
        sources = Entitlement.objects.using(alias)
        grant = Grant.objects.using(alias).filter(
            event_id=speaker.event_id, user_id=speaker.user_id, revoked_at__isnull=True).first()
        if grant is None or sources.filter(speaker_id=speaker.pk).exists():
            continue
        # Migration 0043 copied a speaker-only grant into a hand source, which would outlive the role.
        if grant.role_label == "speaker":
            sources.filter(grant_id=grant.pk, source_kind="manual", revoked_at__isnull=True,
                           permissions=["check_in"]).update(revoked_at=now)
        sources.create(grant_id=grant.pk, makerspace_id=grant.makerspace_id, event_id=grant.event_id,
                       source_kind="speaker", speaker_id=speaker.pk, permissions=["check_in"],
                       created_by_id=speaker.assigned_by_id)
        live = sources.filter(grant_id=grant.pk, revoked_at__isnull=True).values_list("permissions", flat=True)
        grant.permissions = sorted({permission for permissions in live for permission in permissions})
        grant.save(using=alias, update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("events", "0109_paid_seat_problems")]
    operations = [migrations.RunPython(give_speakers_their_source, migrations.RunPython.noop)]
