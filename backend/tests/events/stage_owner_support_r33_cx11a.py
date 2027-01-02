"""Real stage objects and custody-free HTTP helpers for R20 regressions."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.accounts.saved_details.models import MemberSavedDetail, SavedDetailUpdateIntent
from apps.encryption import preparation, tenant_preparation
from apps.encryption.cache import dek_cache
from apps.encryption.crypto import is_envelope
from apps.encryption.models import AccountPiiKey, MakerspaceEncryptionKey, PiiAccountWriteFence
from apps.events.credentials.models import EventCredentialCommand, EventRegistrationCredential
from apps.events.models import Event, EventCommandReceipt, EventRegistration, HackathonApplication
from apps.events.staged_forms import transactions
from apps.events.staged_forms.response_models import StageFormAssignment, StageFormResponse, StageFormResponseRevision
from apps.events.staged_forms.upload_models import StageFormAsset, StageFileCleanup
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import grant_staff_role, make_membership
from tests.encryption.conftest import enabled_encryption
from tests.events.checkin_helpers import make_event, make_member
from tests.events.staged_forms.conftest import stage_env, definition, participant, payload  # noqa: F401
from tests.events.staged_forms.test_inline_submission import outer
from tests.events.staged_forms.test_uploads import stage_upload, create_file  # noqa: F401
from tests.events.test_prize_member_preparation_cx11a import no_custody
from tests.modules.switch_matrix_helpers import live_space


@pytest.fixture
def stage_owner_world(stage_upload):
    env, row, assignment, signed = stage_upload
    env.space.enabled_modules = sorted(set(env.space.enabled_modules) | {"events", "member_accounts", "membership"})
    env.space.save(update_fields=["enabled_modules"])
    membership = make_membership(env.owner, env.space)
    peer = make_member(env.space, username="r33-stage-peer")
    created = create_file(env, row, assignment)
    asset = StageFormAsset.objects.get(pk=created["asset_id"])
    signed.clear()
    return SimpleNamespace(env=env, space=env.space, event=env.event, owner=env.owner, peer=peer,
        row=row, assignment=assignment, response=assignment.response, asset=asset, membership=membership, signed=signed)


def foreign_targets(world):
    space = live_space("r33-stage-foreign", {"events", "member_accounts", "membership"})
    manager = User.objects.create_user(username="r33-foreign-staff-" + space.slug, account_kind="member")
    grant_staff_role(manager, space)
    env = SimpleNamespace(space=space, event=make_event(space), owner=world.owner, manager=manager,
        now=timezone.now(), kind="ordinary")
    registration, application = participant(env)
    row = definition(env, questions=[{"id": "file", "label": "File", "type": "file", "required": True,
        "file": {"purpose": "stage_form_file", "max_files": 2, "max_bytes_each": 10485760}}])
    from apps.events.staged_forms.stage_workflow import activate_locked
    from apps.events.staged_forms.trigger_service import Participant
    with outer(env) as (event, locks):
        assignment = activate_locked(definition=row, subject=Participant(event, env.owner.pk, registration, application), locks=locks)
    asset = StageFormAsset.objects.get(pk=create_file(env, row, assignment)["asset_id"])
    world.signed.clear()
    return row, assignment.response, asset


def snapshot(world):
    models = (Event, MakerspaceEncryptionKey, AccountPiiKey, PiiAccountWriteFence,
        MemberSavedDetail, SavedDetailUpdateIntent, EventCredentialCommand, EventRegistrationCredential,
        EventCommandReceipt, StageFormAssignment, StageFormResponse, StageFormResponseRevision,
        StageFormAsset, StageFileCleanup, EventRegistration, HackathonApplication, MakerspaceMembership, AuditLog)
    return tuple(list(cls.objects.order_by("pk").values()) for cls in models)


@contextmanager
def encrypted(world, cold):
    with enabled_encryption():
        if cold:
            with preparation.prepare_tenants((world.space.pk,)):
                world.asset.original_filename = "private-r33.png"
                world.asset.save(update_fields=["original_filename"])
            assert is_envelope(StageFormAsset.objects.values_list("original_filename", flat=True).get(pk=world.asset.pk))
        assert MakerspaceEncryptionKey.objects.filter(makerspace=world.space).count() == int(cold)
        dek_cache.clear()
        no_custody(world.space)
        try:
            yield
        finally:
            no_custody(world.space)
            dek_cache.clear()


def block_preparation(patch, world):
    from tests.events.preparation_helpers_r18_cx11a import block_all_preparation
    calls = block_all_preparation(patch)
    def forbidden(*args, **kwargs):
        calls.append("stage-key-or-provider")
        raise AssertionError("Refused owner reached stage key/storage preparation")
    patch.setattr(transactions, "prepare_tenant_key", forbidden)
    patch.setattr(tenant_preparation, "prepare_tenant_key", forbidden)
    patch.setattr("apps.events.staged_forms.storage.storage", forbidden)
    return calls


def request(world, client, operation, *, target="owned", body=None):
    row, response, asset = world.row, world.response, world.asset
    if target == "foreign":
        row, response, asset = world.foreign
    missing = 999999 if target == "missing" else 0
    kwargs = {"pk": world.event.pk, "makerspace_id": world.space.pk}
    if operation.startswith("response"):
        kwargs["response_id"] = response.pk + missing
        route = "member-event-stage-response" + ("-submit" if operation == "response-submit" else "")
        method = "get" if operation == "response-read" else "post" if operation == "response-submit" else "put"
    else:
        kwargs["stage_form_id"] = row.pk + (missing if operation in ("file-create", "draft") else 0)
        if operation not in ("file-create", "draft"):
            kwargs["asset_id"] = asset.pk + missing
        route = "member-event-stage-" + ("draft" if operation == "draft" else "file-create" if operation == "file-create"
            else "file-complete" if operation == "file-complete" else "file-download" if operation == "file-download" else "file-detail")
        method = "get" if operation in ("file-read", "file-download") else "delete" if operation == "file-delete" else "post"
    cache.clear()
    value = body or {}
    headers = {"HTTP_IDEMPOTENCY_KEY": str(value["operation_id"])} if "operation_id" in value else {}
    return getattr(client, method)(reverse(route, kwargs=kwargs), value, format="json", **headers)


def command_body(world, operation):
    from uuid import uuid4
    body = {"operation_id": str(uuid4()), "expected_version": 1}
    if operation.startswith("response"):
        body.update({key: value for key, value in payload(world.row, answers={"file": []}).items() if key != "stage_form_id"})
        body["expected_assignment_version"] = world.assignment.version
        if operation == "response-submit":
            StageFormAsset.objects.filter(pk=world.asset.pk).update(state="ready", actual_bytes=world.asset.expected_bytes,
                canonical_mime="image/png", scan_status="skipped", sha256="a" * 64)
            body["answers"] = {"file": [{"asset_id": world.asset.pk, "generation": 1, "sha256": "a" * 64}]}
    if operation == "file-create":
        body.update(expected_version=world.assignment.version, expected_response_version=world.response.version,
                    question_id="file", size_bytes=128, mime="image/png", filename="second.png")
    if operation == "file-complete":
        body["generation"] = 1
    return body


def assert_same_result(actual, expected):
    """A replay may issue a fresh upload expiry for the same immutable reservation."""
    if "upload" not in actual:
        assert actual == expected
        return
    assert {key: value for key, value in actual.items() if key != "upload"} == {
        key: value for key, value in expected.items() if key != "upload"}
    assert {key: value for key, value in actual["upload"].items() if key != "expires_at"} == {
        key: value for key, value in expected["upload"].items() if key != "expires_at"}
    asset = StageFormAsset.objects.get(pk=actual["asset_id"])
    from datetime import timedelta
    assert timezone.now() < actual["upload"]["expires_at"] <= min(
        asset.assignment.effective_due_at, asset.created_at + timedelta(minutes=15))
