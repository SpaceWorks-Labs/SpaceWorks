"""Leased validation with no storage/scanner calls under domain row locks."""
from contextlib import contextmanager, nullcontext
from django.db import transaction
from django.utils import timezone
from apps.events.models import Event, EventSeries
from apps.events.programme_locks import fences, lock_authority
from apps.makerspaces.guards import require_module_locked
from apps.payments.event_payouts.errors import PayoutError, require
from apps.tenant_migration.gate_runtime import boundary_tenant_write
from .definition_models import EventStageForm
from .response_models import StageFormAssignment, StageFormResponse
from .upload_models import StageFormAsset
from .upload_workflow import claim_validation_locked, expire_locked, finish_validation_locked
from .upload_commands import editable
from .file_validation import inspect_file


def scan_options():
    from apps.events.submissions.api_runtime import runtime
    try:
        options = dict(runtime().scan_options)
    except Exception:
        require(False, "scanner_unavailable", status=503)
    require(options.get("backend") in ("none", "clamav"), "scanner_unavailable", status=503)
    return options


@contextmanager
def locked_asset(seed, *, runtime=True):
    event_seed = Event.objects.get(pk=seed.event_id)
    if runtime:
        from apps.accounts.models import User
        from apps.accounts.account_kind_guards import require_member_account
        from apps.presence.guard import require_active_principal
        from apps.makerspaces.guards import require_module
        actor = User.objects.get(pk=seed.owner_member_id)
        require_member_account(actor)
        require_active_principal(actor, event_seed.makerspace)
        from apps.makerspaces.models import MakerspaceMembership
        require(not MakerspaceMembership.objects.filter(user=actor, makerspace=event_seed.makerspace)
            .exclude(status="active").exists(), "account_restricted", status=403)
        require_module(event_seed.makerspace, "events")
        from apps.events.services_capabilities import admit_capabilities
        def revalidate(fresh):
            from django.shortcuts import get_object_or_404
            live = User.objects.get(pk=seed.owner_member_id)
            require_member_account(live)
            require_active_principal(live, fresh.makerspace)
            require(not MakerspaceMembership.objects.filter(user=live, makerspace=fresh.makerspace)
                .exclude(status="active").exists(), "account_restricted", status=403)
            get_object_or_404(StageFormAsset, pk=seed.pk, event=fresh, owner_member=live)
        admit_capabilities(event_seed, "staged_forms.upload_jobs.locked_asset", revalidate=revalidate)
    from .transactions import prepared_keys
    keys = prepared_keys(event_seed.makerspace_id) if runtime else nullcontext()
    with boundary_tenant_write(event_seed.makerspace_id), keys, transaction.atomic(), fences(
        tenant_ids=(event_seed.makerspace_id,), account_ids=(seed.owner_member_id,) if runtime else ()):
        if event_seed.series_id:
            EventSeries.objects.select_for_update().get(pk=event_seed.series_id)
        event = Event.objects.select_for_update().get(pk=seed.event_id)
        if runtime:
            event.makerspace = require_module_locked(event.makerspace_id, "events")
            from apps.accounts.models import User
            from apps.accounts.account_kind_guards import require_member_account
            from apps.presence.guard import require_active_principal
            from apps.makerspaces.models import MakerspaceMembership
            actor = lock_authority(User.objects.get(pk=seed.owner_member_id), event)
            require_member_account(actor)
            require_active_principal(actor, event.makerspace)
            require(not MakerspaceMembership.objects.filter(user=actor, makerspace=event.makerspace).exclude(status="active").exists(),
                    "account_restricted", status=403)
        assignment_seed = StageFormAssignment.objects.get(pk=seed.assignment_id)
        EventStageForm.objects.select_for_update().get(pk=assignment_seed.stage_form_id)
        assignment = StageFormAssignment.objects.select_for_update().get(pk=seed.assignment_id)
        StageFormResponse.objects.select_for_update().get(assignment=assignment)
        asset = StageFormAsset.objects.select_for_update().get(pk=seed.pk)
        asset.event, asset.assignment = event, assignment
        yield asset


def validate_asset(asset_id, *, store=None):
    seed = StageFormAsset.objects.select_related("event").get(pk=asset_id)
    # The source lock-only boundary spans scanner/storage I/O; the event and
    # account transactions below remain short and never include those calls.
    with boundary_tenant_write(seed.event.makerspace_id):
        return _validate_asset(seed, store=store)


def validation_editable(asset, *, actor, now):
    try:
        editable(asset.assignment, actor=actor, now=now)
    except PayoutError as exc:
        if exc.detail.get("code") != "stage_response_closed":
            raise
        from .trigger_service import participation_live

        row = asset.assignment
        # A reschedule may temporarily close a previously open upload window.
        if (row.state == "scheduled" and row.event.status != "cancelled" and not row.imported_paused
                and row.next_stage_locked_at is None and row.response.state in ("draft", "submitted")
                and participation_live(row) and now < row.opens_at
                and (asset.expires_at is None or now < asset.expires_at)):
            return False
        expire_locked(asset, now=now)
        return False
    if asset.expires_at and now >= asset.expires_at:
        expire_locked(asset, now=now)
        return False
    return True


def _validate_asset(seed, *, store=None):
    from apps.accounts.models import User
    from apps.events.submissions.scanning import scan
    from .storage import storage, ScanReader
    actor = User.objects.get(pk=seed.owner_member_id)
    with locked_asset(seed) as asset:
        now = timezone.now()
        if asset.state not in ("uploaded", "validating"):
            return asset.state
        if asset.lease_until and asset.lease_until > now:
            return asset.state
        if not validation_editable(asset, actor=actor, now=now):
            return asset.state
        token = claim_validation_locked(asset, now=now)
    result, error = None, None
    try:
        store = store or storage()
        data, source_version = store.read_uploaded(asset)
        result = inspect_file(data, declared_mime=asset.declared_mime, expected_bytes=asset.expected_bytes)
        # The snapshotted policy cannot silently downgrade if deployment changes.
        options = scan_options()
        if asset.scanner_policy == "clamav":
            options["backend"] = "clamav"
        scanned = scan(ScanReader(data), **options)
        require(scanned.status in ("clean", "skipped"), "stage_file_infected", status=400)
        result.update(scan_status=scanned.status, scanner_version=scanned.version, staging_version_id=source_version,
                      final_version_id=store.promote_bytes(asset, data, result["sha256"]), error_code="")
    except Exception as exc:
        result = None
        detail = getattr(exc, "detail", {})
        error = getattr(exc, "code", None) or (str(detail.get("code")) if isinstance(detail, dict) and detail.get("code") else "storage_unavailable")
        if error not in {"scanner_unavailable", "scanner_incomplete", "storage_unavailable", "stage_decoder_unavailable",
                         "stage_file_size_mismatch", "stage_file_type_unsupported", "stage_file_invalid", "stage_file_infected", "stage_final_collision"}:
            error = "stage_file_invalid"
    with locked_asset(seed) as current:
        if current.lease_token == token and validation_editable(current, actor=actor, now=timezone.now()):
            finish_validation_locked(current, token=token, result=result, error_code=error)
    return current.state
