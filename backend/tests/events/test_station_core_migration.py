"""Check station credential conversion, current login, and reversal in disposable schemas."""

import hashlib
import hmac
from datetime import timedelta
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from django.contrib.auth.hashers import make_password
from django.db import connection, transaction
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.state import ModelState, ProjectState
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.apiclients.crypto import encrypt_secret
from apps.makerspaces.module_registry import default_enabled_module_keys


pytestmark = pytest.mark.django_db(transaction=True)


def _assert_current_station_login(schema, space, events, snapshots):
    from apps.audit.keys import provision_audit_mac_key
    from apps.audit.models import AuditLog, AuditMacKey
    from apps.events.models import Event
    from apps.events.models_categories import EventCategory
    from apps.events.services_station import start_session, station_url
    from apps.makerspaces.models import Makerspace

    runtime_schema = connection.ops.quote_name(f"station_runtime_{uuid4().hex}")
    with transaction.atomic():
        try:
            # Shadow the historical Event and Makerspace with today's columns. The
            # real service still reads the bindings and credentials created by 0023.
            with connection.cursor() as cursor:
                cursor.execute(f"CREATE SCHEMA {runtime_schema}")
                cursor.execute(f"SET LOCAL search_path TO {runtime_schema}, {schema}, public")
            with connection.schema_editor() as editor:
                for model in (Makerspace, EventCategory, Event, AuditLog, AuditMacKey):
                    editor.create_model(model)

            # Keep the event IDs that the converted bindings and PIN digests use.
            Makerspace.objects.bulk_create([Makerspace(
                pk=space.pk,
                name=space.name,
                slug=space.slug,
                enabled_modules=space.enabled_modules,
                enabled_features=space.enabled_features,
            )])
            Event.objects.bulk_create([
                Event(
                    pk=event.pk, makerspace_id=event.makerspace_id, title=event.title,
                    status=event.status, starts_at=event.starts_at, ends_at=event.ends_at,
                    is_public=event.is_public,
                )
                for event in events
            ])
            provision_audit_mac_key(space.pk)

            enabled, disabled = snapshots
            event, credential, _session_id, _cookie, _expires_at = start_session(
                enabled["public_token"], pin=enabled["pin"]
            )
            assert credential.public_token == enabled["public_token"]
            assert station_url(event, credential.public_token).endswith(
                f"/event-check-in/{enabled['public_token']}"
            )
            with pytest.raises(PermissionDenied) as denied:
                start_session(disabled["public_token"], pin=disabled["pin"])
            assert denied.value.status_code == 403
            assert denied.value.get_codes() == "permission_denied"
        finally:
            # Restore the historical search path before reversing the conversion.
            transaction.set_rollback(True)


def test_event_station_credentials_copy_losslessly_and_reverse(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")
    settings.EVENT_STATION_PIN_PEPPER = "migration-test-event-station-pepper"
    from_target = [
        ("events", "0022_event_search_vector"),
        ("makerspaces", "0072_enable_charge_tracking_for_existing_makerspaces"),
    ]
    station_prerequisites = [
        ("makerspaces", "0073_member_card_live_per_membership"),
        ("makerspaces", "0074_manage_devices_action"),
        ("makerspaces", "0075_shared_station"),
    ]
    loader = MigrationLoader(connection)
    before = loader.project_state(from_target)
    old_apps = before.apps
    binding_migration = loader.disk_migrations["events", "0023_event_station_binding"]

    # Keep foreign keys to unused models inside the disposable schema.
    stubs = {}
    for label in ("accounts.User", "events.EventSeries", "makerspaces.MakerspaceMembership"):
        model = old_apps.get_model(label)
        pk = model._meta.pk
        stubs[model._meta.app_label, model._meta.model_name] = ModelState(
            model._meta.app_label, model._meta.object_name, [(pk.name, pk.clone())],
            options={"db_table": model._meta.db_table},
        )
    stub_apps = ProjectState(stubs).apps

    schema = connection.ops.quote_name(f"station_migration_{uuid4().hex}")
    events = []
    snapshots = []

    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(f"CREATE SCHEMA {schema}")
            cursor.execute(f"SET LOCAL search_path TO {schema}, public")
        Makerspace = old_apps.get_model("makerspaces", "Makerspace")
        Event = old_apps.get_model("events", "Event")
        OldCredential = old_apps.get_model(
            "events", "EventCheckInStationCredential"
        )
        with connection.schema_editor() as editor:
            for model in (
                *stub_apps.get_models(),
                Makerspace, Event, OldCredential,
                old_apps.get_model("makerspaces", "MemberCard"),
                old_apps.get_model("makerspaces", "MakerspaceRole"),
            ):
                editor.create_model(model)

        space = Makerspace.objects.create(
            name="Station migration",
            slug="station-migration",
            # `events` is an OPTIONAL module, so it is absent from the JSONField default a
            # historical model still applies -- and `events.offline_checkin` resolves through
            # its parent module, so rotate() would refuse the feature without this.
            enabled_modules=sorted({*default_enabled_module_keys(), "events"}),
            enabled_features=["events.offline_checkin"],
        )
        now = timezone.now()
        for index, enabled in enumerate((True, False), start=1):
            event = Event.objects.create(
                makerspace_id=space.pk,
                title=f"Station migration {index}",
                status="published",
                starts_at=now - timedelta(hours=1),
                ends_at=now + timedelta(hours=1),
                is_public=True,
            )
            events.append(event)
            pin = f"{index:08d}"
            version = index + 2
            message = (
                f"spaceworks:event-station-pin:v1:{event.pk}:{version}:{pin}"
            ).encode()
            material = hmac.new(
                settings.EVENT_STATION_PIN_PEPPER.encode(),
                message,
                hashlib.sha256,
            ).hexdigest()
            created_at = now - timedelta(days=index)
            updated_at = created_at + timedelta(minutes=5)
            token = uuid4()
            ciphertext = encrypt_secret(pin)
            row = OldCredential.objects.create(
                event_id=event.pk,
                public_token=token,
                pin_digest=make_password(material),
                pin_ciphertext=ciphertext,
                version=version,
                is_enabled=enabled,
                rotated_at=created_at,
                disabled_at=None if enabled else updated_at,
            )
            OldCredential.objects.filter(pk=row.pk).update(
                created_at=created_at,
                updated_at=updated_at,
            )
            snapshots.append({
                "event_id": event.pk,
                "pin": pin,
                "public_token": token,
                "pin_digest": row.pin_digest,
                "pin_ciphertext": bytes(ciphertext),
                "version": version,
                "is_enabled": enabled,
                "rotated_at": created_at,
                "disabled_at": None if enabled else updated_at,
                "created_at": created_at,
                "updated_at": updated_at,
            })

        with connection.schema_editor() as editor:
            # Check fixture FKs before altering tables with pending constraint triggers.
            editor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            before_binding = before.clone()
            for node in station_prerequisites:
                loader.disk_migrations[node].apply(before_binding, editor)
            after = binding_migration.apply(before_binding.clone(), editor)
        new_apps = after.apps
        Station = new_apps.get_model("makerspaces", "Station")
        Credential = new_apps.get_model("makerspaces", "StationCredential")
        Binding = new_apps.get_model("events", "EventStationBinding")
        for snapshot in snapshots:
            binding = Binding.objects.get(event_id=snapshot["event_id"])
            station = Station.objects.get(pk=binding.station_id)
            credential = Credential.objects.get(station_id=station.pk)
            assert station.makerspace_id == space.pk
            assert station.kind == "event_checkin"
            assert station.name == f"event-{snapshot['event_id']}"
            assert station.created_by_id is None
            assert station.created_at == snapshot["created_at"]
            assert station.updated_at == snapshot["updated_at"]
            assert binding.created_at == snapshot["created_at"]
            for field in (
                "public_token", "pin_digest", "version", "is_enabled",
                "rotated_at", "disabled_at", "created_at", "updated_at",
            ):
                assert getattr(credential, field) == snapshot[field]
            assert bytes(credential.pin_ciphertext) == snapshot["pin_ciphertext"]

        _assert_current_station_login(schema, space, events, snapshots)

        # Recreate the legacy table, run 0023's reverse copy, then remove the binding.
        with connection.schema_editor() as editor:
            binding_migration.unapply(before_binding, editor)
        Restored = before_binding.apps.get_model("events", "EventCheckInStationCredential")
        for snapshot in snapshots:
            restored = Restored.objects.get(event_id=snapshot["event_id"])
            for field in (
                "public_token", "pin_digest", "version", "is_enabled",
                "rotated_at", "disabled_at", "created_at", "updated_at",
            ):
                assert getattr(restored, field) == snapshot[field]
            assert bytes(restored.pin_ciphertext) == snapshot["pin_ciphertext"]
        transaction.set_rollback(True)
