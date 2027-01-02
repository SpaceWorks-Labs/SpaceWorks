from contextlib import nullcontext
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from django.http import Http404
from openpyxl import load_workbook
from rest_framework import serializers
from rest_framework.test import APIRequestFactory

from apps.accounts.models import User
from apps.accounts.reauthentication import RecentAuthenticationRequired
from apps.admin_api import bulk_import_qr, cloud_work, exports, member_register_filters, views_inventory_images
from apps.admin_api import views_machine_candidates, views_machine_operators
from apps.admin_api import views_machine_service_common, views_platform_payments, views_platform_social, views_user_access
from apps.audit.presentation import project_meta
from apps.integrations import dispatch_outbox, notification_catalog_legacy, notification_wa_journal
from apps.integrations.messaging.sources import current_scope
from apps.integrations.messaging.webhook_payloads import meta_payloads
from apps.integrations.notification_wa_meta_callbacks import verified_item_event
from apps.integrations.models import EmailLog
from apps.managed_hosting import limit_thresholds, plan_overlimit
from apps.makerspaces.models import MakerspaceMembership
from apps.operations.cloud_jobs import rollups
from apps.notifications import preferences
from apps.operations.serializers_report_views import ReportViewStateSerializer


def test_machine_operator_patch_rejects_non_object_after_authority(monkeypatch):
    machine = SimpleNamespace()
    authority = Mock(return_value=machine)
    monkeypatch.setattr(views_machine_operators, "_delegation_machine", authority)
    monkeypatch.setattr(views_machine_operators.MachineOperatorDetailView, "initial", lambda *a, **kw: None)
    request = APIRequestFactory().patch("/machine/operator/", [], format="json")
    response = views_machine_operators.MachineOperatorDetailView.as_view()(request, pk=4, user_pk=7)

    assert response.status_code == 400
    assert response.data["non_field_errors"][0].code == "invalid"
    assert authority.call_args.args[1] == 4


def test_machine_operator_candidates_exclude_dump_accounts(monkeypatch):
    machine = SimpleNamespace(makerspace_id=44)
    members, staff, users = MagicMock(), MagicMock(), MagicMock()
    users.filter.return_value.filter.return_value.order_by.return_value = []
    monkeypatch.setattr(User, "objects", users)
    monkeypatch.setattr(MakerspaceMembership, "objects", members)
    monkeypatch.setattr(MakerspaceMembership, "staff_tracks", staff)
    monkeypatch.setattr(views_machine_candidates, "resolve_machine", lambda *a: machine)
    monkeypatch.setattr(views_machine_candidates.access, "can_delegate_operators", lambda *a: True)
    monkeypatch.setattr(views_machine_candidates, "require_module", Mock())
    monkeypatch.setattr(views_machine_candidates, "narrow_user_queryset", lambda rows, *a: rows)
    response = views_machine_candidates.MachineOperatorCandidatesView().get(SimpleNamespace(user=object()), 5)

    assert response.status_code == 200
    assert response.data == []
    assert members.filter.call_args.kwargs["makerspace_id"] == 44
    assert staff.filter.call_args.kwargs["makerspace_id"] == 44
    assert users.filter.call_args.kwargs["is_tenant_dump_stub"] is False


def test_member_register_chip_narrows_before_details(monkeypatch):
    from apps.admin_api import roster_filters, views_member_memberships

    base = Mock()
    narrowed = Mock()
    base.filter.return_value = narrowed
    params = {"details": "complete"}
    space = object()
    chip = next(iter(member_register_filters.TERM_CHIPS))
    monkeypatch.setattr(roster_filters, "apply_roster_filters", lambda rows, *a: rows)
    monkeypatch.setattr(views_member_memberships, "_more_roster_filters", lambda rows, *a: rows)
    monkeypatch.setattr(member_register_filters, "_apply_groupings", lambda rows, *a: rows)
    monkeypatch.setattr(member_register_filters, "chip_from_params", lambda *a: chip)
    monkeypatch.setattr(member_register_filters, "term_chip_member_ids", lambda *a: [3, 8])
    details = Mock(return_value=narrowed)
    monkeypatch.setattr(member_register_filters, "_apply_details", details)

    assert member_register_filters.apply_member_filters(base, params, space) is narrowed
    base.filter.assert_called_once_with(pk__in=[3, 8])
    details.assert_called_once_with(narrowed, params, space)


def test_image_replay_does_not_finalize_or_delete_linked_bytes(monkeypatch):
    key = "items/1/9f2ff9a4-8760-4a77-b41e-84762c7bd8a1.png"
    product = SimpleNamespace(pk=4, makerspace_id=1, image_key=key)
    view = views_inventory_images.InventoryProductImageView()
    monkeypatch.setattr(view, "_product", Mock(return_value=product))
    monkeypatch.setattr(views_inventory_images, "InventoryProductAdminSerializer",
                        Mock(return_value=SimpleNamespace(data={"id": 4})))
    finalize = Mock(side_effect=AssertionError("A linked object must not be promoted again"))
    delete = Mock(side_effect=AssertionError("A linked object must not be deleted"))
    monkeypatch.setattr(views_inventory_images.public_image_storage, "finalize_upload", finalize)
    monkeypatch.setattr(views_inventory_images.public_image_storage, "delete_object", delete)

    response = view.put.__wrapped__(view, SimpleNamespace(data={"object_key": key}), 4)

    assert response.status_code == 200
    assert response.data == {"id": 4}
    finalize.assert_not_called()
    delete.assert_not_called()


@pytest.mark.parametrize("context", ["provider string", ["provider list"], {"id": "reference"}])
def test_meta_journal_normalizes_context_and_retains_item(monkeypatch, context):
    recorded = Mock()
    monkeypatch.setattr(notification_wa_journal, "accept_callback", recorded)
    monkeypatch.setattr(notification_wa_journal, "verified_item_event", Mock(return_value=None))
    notification_wa_journal.accept_meta_item(None, ("statuses", {"id": "event", "context": context}))

    assert recorded.call_args.kwargs["protection"]["context_id"] == (
        "reference" if isinstance(context, dict) else ""
    )
    assert recorded.call_args.kwargs["extra"]["id"] == "event"


@pytest.mark.parametrize(("machine_id", "machine_type_id", "expected"), [
    (10, None, {"machine_id": 10}), (None, 4, {"machine_type_id": 4}),
])
def test_access_grant_uses_its_actual_scope(machine_id, machine_type_id, expected):
    delivery = SimpleNamespace(feature="certifications", source_type="machine_access_grant")
    row = SimpleNamespace(machine_id=machine_id, machine_type_id=machine_type_id)
    assert current_scope(delivery, row) == expected


def test_meta_malformed_preference_and_status_do_not_block_valid_siblings():
    valid = {"id": "known", "status": "sent"}
    content = {"entry": [{"changes": [{"value": {
        "metadata": {"phone_number_id": "phone"},
        "statuses": [{"id": "bad", "status": ["sent"]}, valid],
        "user_preferences": [{"value": {"stop": True}}],
    }}]}]}
    result = list(meta_payloads(content, "phone"))
    assert [(kind, key) for kind, key, _ in result] == [("status", "known:sent")]
    config = SimpleNamespace(pk=1, generation=1)
    assert verified_item_event(config, "user_preferences", {
        "wa_id": "15555550123", "value": ["stop"],
    }) is None


def test_preferences_use_api_stream_for_mandatory_events(monkeypatch):
    from apps.integrations import quiet_hours, recipients

    scoped = Mock()
    scoped.filter.return_value = []
    monkeypatch.setattr(preferences.rbac, "scope_personal_notifications", Mock(return_value=scoped))
    monkeypatch.setattr(recipients, "category_available", lambda *args: True)
    monkeypatch.setattr(quiet_hours, "timing_policy", lambda *args: None)
    monkeypatch.setattr(preferences, "FEATURE_EVENTS", {"api_access": ["changed"]})
    monkeypatch.setattr(preferences, "personal_enabled", lambda *args, **_more: True)
    monkeypatch.setattr(preferences, "channel_available", lambda *args: True)
    monkeypatch.setattr(preferences, "mandatory_email", lambda stream, event: stream == "api" and event == "changed")

    cells = preferences.preference_cells(object(), SimpleNamespace(pk=10))
    assert [row["mandatory_events"] for row in cells if row["channel"] == "email"] == [["changed"]]
    assert all(not row["mandatory_events"] for row in cells if row["channel"] != "email")


def test_adapter_detection_supports_owner_without_enabling_personal_rooms():
    rows = {row[3]: row for row in notification_catalog_legacy.ROWS if row[1] == "adapter_detection"}
    assert set(rows) == {"requester", "staff"}
    assert rows["requester"][5] is False
    assert rows["staff"][5] is True


def test_social_settings_audit_exposes_names_and_hides_private_values():
    assert project_meta("platform.social_auth_settings_updated", {
        "changed_fields": ["github_client_secret"],
        "github_client_secret": "never returned",
    }) == ({"changed_fields": ["github_client_secret"]}, True)


@pytest.mark.parametrize(("status", "lease_token", "prior_error"), [
    (EmailLog.Status.SENDING, "lease", ""),
    (EmailLog.Status.SENT, "", ""),
    (EmailLog.Status.SKIPPED, "", ""),
    (EmailLog.Status.PENDING, "lease", "email_acceptance_uncertain"),
])
def test_queue_publish_failure_does_not_overwrite_worker_outcome(monkeypatch, status, lease_token, prior_error):
    from apps.encryption import write_fence
    from apps.integrations import tasks

    log = SimpleNamespace(status=status, error=prior_error, lease_token=lease_token, save=Mock(), makerspace_id=1)
    logs = MagicMock()
    logs.only.return_value.filter.return_value.first.return_value = log
    logs.select_for_update.return_value.filter.return_value.first.return_value = log
    monkeypatch.setattr(dispatch_outbox.EmailLog, "objects", logs)
    monkeypatch.setattr(dispatch_outbox.transaction, "atomic", nullcontext)
    monkeypatch.setattr(write_fence, "assert_mapped_write_allowed", Mock())
    monkeypatch.setattr(tasks.deliver_email_task, "delay", Mock(side_effect=OSError("broker disconnected")))

    dispatch_outbox._enqueue(5)

    assert log.status == status
    assert log.error == prior_error
    log.save.assert_not_called()


def test_rollup_does_not_create_cursor_before_source_admission(monkeypatch):
    from apps.makerspaces.models import Makerspace

    context = SimpleNamespace(checkpoint={}, limit=5, check=Mock())
    makerspaces = MagicMock()
    makerspaces.filter.return_value = makerspaces
    makerspaces.order_by.return_value = makerspaces
    makerspaces.__getitem__.return_value = [SimpleNamespace(pk=12)]
    makerspaces.exists.return_value = False
    cursor = Mock(side_effect=AssertionError("no cursor outside tenant gate"))
    monkeypatch.setattr(Makerspace, "objects", makerspaces)
    monkeypatch.setattr(rollups, "live_space_ids", Mock(return_value=[12]))
    monkeypatch.setattr(rollups, "servable_queryset", lambda query: query)
    monkeypatch.setattr(rollups, "fanout_tenant_write", Mock(return_value=nullcontext(False)))
    monkeypatch.setattr(rollups, "prepare_cursor", cursor)  # the cursor is created only through prepare_cursor

    result = rollups.chunk(context)

    makerspaces.filter.assert_any_call(pk__in=[12])
    assert result.complete is True
    assert result.processed == 0
    cursor.assert_not_called()


def test_bulk_import_rejects_duplicate_labels_across_cloud_pages(monkeypatch):
    rows = [{"QR": "  DUPLICATE  "}, *[{"QR": ""} for _ in range(25)], {"QR": "DUPLICATE"}]
    mapping = {"qr_code": "QR"}
    duplicates = bulk_import_qr.duplicate_rows(rows, mapping)
    assert duplicates == {"DUPLICATE": [2, 28]}
    complete = Mock()
    monkeypatch.setattr(cloud_work, "_complete_job", complete)
    job = SimpleNamespace(status="running")

    cloud_work._finish_duplicate_apply(job, duplicates, mapping, "matching digest", len(rows))

    result = complete.call_args.args[1]
    assert result["applied"] is False
    assert result["created"] == result["updated"] == 0
    assert [(row["row"], row["code"], set(row["errors"])) for row in result["errors"]] == [
        (2, "invalid_row", {"qr_code"}), (28, "invalid_row", {"qr_code"}),
    ]
    assert "28" in result["errors"][0]["errors"]["qr_code"]


def test_stale_report_key_has_typed_validation_error():
    class ParentSerializer(serializers.Serializer):
        state = ReportViewStateSerializer()

    serializer = ParentSerializer(
        SimpleNamespace(state={"report_key": "removed-report"}), data={"state": {"columns": []}}, partial=True
    )
    assert serializer.is_valid() is False
    assert serializer.errors["state"]["report_key"][0].code == "invalid"


def test_xlsx_strips_illegal_control_bytes_and_still_neutralizes_formulas():
    response = exports.xlsx_response([["\x0b=SUM(1,2)", "safe\x00value"]], "test.xlsx")
    sheet = load_workbook(BytesIO(response.content)).active
    assert sheet["A1"].data_type == "s"
    assert sheet["A1"].value == "'=SUM(1,2)"
    assert sheet["B1"].value == "safevalue"


@pytest.mark.parametrize(("row", "expected"), [
    ({"percent": None}, False),
    ({"percent": None, "amounts": None}, False),
    ({"percent": None, "amounts": []}, True),
    ({"percent": 0}, True),
])
def test_threshold_usage_distinguishes_unknown_from_known_zero(row, expected):
    assert limit_thresholds._has_usage(row) is expected


@pytest.mark.parametrize("all_over", [False, True])
def test_hosting_plan_full_preview_scans_past_first_fifty(monkeypatch, all_over):
    spaces = [SimpleNamespace(pk=pk, name=f"Space {pk}", enabled_modules=[]) for pk in range(1, 61)]
    rows = [SimpleNamespace(makerspace=space) for space in spaces]
    query = MagicMock()
    query.select_related.return_value.order_by.return_value = query
    query.iterator.side_effect = lambda **kwargs: iter(rows)
    query.__getitem__.side_effect = rows.__getitem__
    monkeypatch.setattr(plan_overlimit.SpacePlanAssignment.objects, "filter", Mock(return_value=query))
    monkeypatch.setattr(plan_overlimit, "plan_usage", lambda space: {"resources": [{
        "key": "members", "label": "Members", "unit": "count",
        "used": 2 if all_over or space.pk == 51 else 0, "limit": 1,
    }]})
    monkeypatch.setattr(plan_overlimit, "disallowed_modules", lambda *a: [])

    legacy = plan_overlimit.over_limit_summary(object())
    full = plan_overlimit.over_limit_summary(object(), full_scan=True)

    assert set(legacy) == {"over_limit"}
    assert len(legacy["over_limit"]) == (50 if all_over else 0)
    assert full["checked"] == 60
    assert full["over_limit_total"] == (60 if all_over else 1)
    assert [row["makerspace_id"] for row in full["over_limit"]] == (
        list(range(1, 51)) if all_over else [51]
    )


@pytest.mark.parametrize("view_class", [
    views_user_access.RestrictUserView,
    views_user_access.ResetUserPasswordView,
    views_user_access.RestoreUserAccessView,
])
def test_user_access_step_up_is_default_off_and_checks_opt_in(monkeypatch, settings, view_class):
    from rest_framework.views import APIView

    monkeypatch.setattr(APIView, "initial", lambda *args, **kwargs: None)
    proof = Mock(side_effect=RecentAuthenticationRequired())
    monkeypatch.setattr(views_user_access, "require_recent_reauth", proof)
    view = view_class()
    request = SimpleNamespace(method="POST")
    settings.ADMIN_USER_ACCESS_REAUTH_REQUIRED = False  # the opt-out (default ON since decision 2160)
    view.initial(request)
    proof.assert_not_called()

    settings.ADMIN_USER_ACCESS_REAUTH_REQUIRED = True
    with pytest.raises(RecentAuthenticationRequired) as error:
        view.initial(request)
    assert error.value.status_code == 403
    assert error.value.detail["code"] == "recent_reauth_required"


@pytest.mark.parametrize(("module", "view_class", "model"), [
    (views_platform_payments, views_platform_payments.PlatformStripeConnectSettingsView,
     views_platform_payments.PlatformStripeConnectSettings),
    (views_platform_social, views_platform_social.PlatformSocialAuthSettingsView,
     views_platform_social.PlatformSocialAuthSettings),
])
def test_platform_step_up_only_gates_patch_when_enabled(monkeypatch, settings, module, view_class, model):
    monkeypatch.setattr(views_platform_payments, "hosts_other_spaces", lambda: True)
    stored = object()
    monkeypatch.setattr(model, "load", lambda: stored)
    proof = Mock(side_effect=RecentAuthenticationRequired())
    monkeypatch.setattr(module, "require_recent_reauth", proof)
    view = view_class()
    view.request = SimpleNamespace(method="PATCH")
    settings.PLATFORM_SETTINGS_REAUTH_REQUIRED = False  # the opt-out (default ON since decision 2160)
    assert view.get_object() is stored
    proof.assert_not_called()

    settings.PLATFORM_SETTINGS_REAUTH_REQUIRED = True
    view.request.method = "GET"
    assert view.get_object() is stored
    view.request.method = "PATCH"
    with pytest.raises(RecentAuthenticationRequired) as error:
        view.get_object()
    assert error.value.status_code == 403
    assert error.value.detail["code"] == "recent_reauth_required"


def test_platform_stripe_step_up_keeps_self_hosted_response_concealed(monkeypatch, settings):
    monkeypatch.setattr(views_platform_payments, "hosts_other_spaces", lambda: False)
    proof = Mock()
    monkeypatch.setattr(views_platform_payments, "require_recent_reauth", proof)
    settings.PLATFORM_SETTINGS_REAUTH_REQUIRED = True
    view = views_platform_payments.PlatformStripeConnectSettingsView()
    view.request = SimpleNamespace(method="PATCH")
    with pytest.raises(Http404):
        view.get_object()
    proof.assert_not_called()


def test_strict_machine_scope_reuses_list_requester_lookup(monkeypatch):
    # Always on since line-operations-03-r2 (P3-F12): no switch, the list's lookup applies to every job path.
    rows = Mock()
    scoped_rows = Mock()
    narrow = Mock(return_value=scoped_rows)
    monkeypatch.setattr(views_machine_service_common, "narrow_user_queryset", narrow)
    actor = object()
    assert views_machine_service_common._requester_scope(rows, actor, 42) is scoped_rows
    narrow.assert_called_once_with(rows, actor, 42, "requester_id", "manage_machines")
