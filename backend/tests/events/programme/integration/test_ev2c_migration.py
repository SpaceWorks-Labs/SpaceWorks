"""Populated JSON conversion/custody backfill and fail-closed permanent receipt downgrade."""
import json
from datetime import timedelta
from importlib import import_module
from uuid import uuid4

import pytest
from django.db import DatabaseError, connection, transaction
from django.db.migrations.loader import MigrationLoader
from django.utils import timezone

from apps.accounts.models import User
from apps.encryption.models import PiiMakerspaceWriteFence
from apps.makerspaces.models import Makerspace

pytestmark = pytest.mark.django_db(transaction=True)


def test_populated_upgrade_preserves_private_documents_and_backfills_permanent_custody():
    loader = MigrationLoader(connection)
    before = loader.project_state([("events", "0045_g2b_subject_lifecycle")])
    after = loader.project_state([("events", "0046_g2c_private_assets")])
    old, current = before.apps, after.apps
    migration = import_module("apps.events.migrations.0046_g2c_private_assets")
    *schema_operations, _, guards = migration.Migration.operations
    schema = connection.ops.quote_name(f"ev2c_{uuid4().hex}")

    with transaction.atomic():
        try:
            # The historical event tables reference tenant and account rows at the live leaf.
            space = Makerspace.objects.create(name="Custody upgrade", slug="ev2c-upgrade")
            PiiMakerspaceWriteFence.objects.get_or_create(makerspace_id=space.pk)
            user = User.objects.create(username="ev2c-upgrade", account_kind="member")

            # The disposable schema starts with 0045's document fields and no custody table.
            with connection.cursor() as cursor:
                cursor.execute(f"CREATE SCHEMA {schema}")
                cursor.execute(f"SET LOCAL search_path TO {schema}, public")
            with connection.schema_editor() as editor:
                for name in (
                    "Event", "HackathonTeam", "HackathonSubmission", "SubmissionSnapshot",
                    "SubmissionIntegrityFlag", "SubmissionAsset", "HackathonParticipantAsset",
                ):
                    editor.create_model(old.get_model("events", name))

            now = timezone.now()
            event = old.get_model("events", "Event").objects.create(
                makerspace_id=space.pk, title="Custody upgrade", starts_at=now, ends_at=now + timedelta(hours=1),
            )
            team = old.get_model("events", "HackathonTeam").objects.create(
                event_id=event.pk, leader_id=user.pk, name="Historical makers", state="disbanded",
            )
            answers = {"emergency": {"name": "Private upgrade contact"}}
            project = old.get_model("events", "HackathonSubmission").objects.create(
                event_id=event.pk, team_id=team.pk, form_answers=answers,
            )
            ident = uuid4()
            asset = old.get_model("events", "HackathonParticipantAsset").objects.create(
                event_id=event.pk, member_id=user.pk, uploaded_by_id=user.pk, public_id=ident,
                kind="resume", extension="pdf", subtype="pdf", original_filename="resume.pdf",
                declared_mime="application/pdf", declared_bytes=8, effective_cap=10, reserved_bytes=8,
                object_key=f"final/{ident}", staging_key=f"staging/{ident}", verification_key=f"verification/{ident}",
            )

            with connection.schema_editor() as editor:
                # Validate deferred fixture FKs before altering the populated tables.
                editor.execute("SET CONSTRAINTS ALL IMMEDIATE")
                for operation in schema_operations:
                    operation.database_forwards("events", editor, before, after)
                migration.custody_existing(current, editor)
                guards.database_forwards("events", editor, before, after)

            converted = current.get_model("events", "HackathonSubmission").objects.get(pk=project.pk)
            assert json.loads(converted.form_answers) == answers
            receipt = current.get_model("events", "EventAssetObligation").objects.get(asset_uuid=ident)
            assert receipt.asset_id_snapshot == asset.pk and receipt.reserved_bytes == 8
            assert (receipt.object_key, receipt.staging_key, receipt.verification_key) == (
                asset.object_key, asset.staging_key, asset.verification_key,
            )
            with pytest.raises(DatabaseError, match=r"^Permanent asset obligations prevent downgrade\b"):
                with connection.schema_editor() as editor:
                    guards.database_backwards("events", editor, after, before)
        finally:
            # Roll back the schema, search path and fixtures before the transactional test flush.
            transaction.set_rollback(True)
