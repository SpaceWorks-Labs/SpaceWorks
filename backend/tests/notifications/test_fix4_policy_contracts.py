"""R1-7/8: typed configuration contracts and exact source timing claims."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from django.urls import path
from drf_spectacular.generators import SchemaGenerator

pytestmark = pytest.mark.area_notifications


def test_all_legacy_descriptors_match_independent_timing_contract(monkeypatch):
    from apps.integrations.notification_catalog_legacy import ROWS, descriptors
    from apps.integrations.notification_personal_quiet import until
    end = datetime(2026, 11, 17, 10, tzinfo=timezone.utc)
    monkeypatch.setattr("apps.integrations.quiet_hours.quiet_until", lambda *_: end)
    monkeypatch.setattr("apps.integrations.notification_personal_policy.preference_for", lambda *_: None)
    immediate_sources = {"accounts.security_medium", "accounts.authority_medium"}
    immediate_events = {"return_reminder", "closed_with_issue", "series_generation_failed"}
    digest_pairs = {("event.reimbursement.queue", key) for key in (
        "reimbursement.queue", "reimbursement.claim_submitted", "reimbursement.claim_appealed")} | {
        ("finance.event_payout.review", "event_payout.payee_review_required")}
    for category, event, source, audience, _, _, transport, _ in ROWS:
        row = next(item for item in descriptors(category, event) if item["source_kind"] == source and item["audience"] == audience)
        quiet = transport == "envelope" and source not in immediate_sources and event not in immediate_events
        digest = "event_option_email_only" if (source, event) in digest_pairs else "none"
        assert (row["timing"], row["quiet_hours"], row["digest"]) == ("immediate", quiet, digest), row
        if transport == "envelope":
            stream = {"hardware_requests": "hardware", "members": "membership"}.get(category, category)
            if source in immediate_sources:
                stream = "accounts" if source == "accounts.authority_medium" else "account"
            envelope = SimpleNamespace(source_kind=source, stream=stream, event=event, audience=audience,
                feature=category, makerspace=None, recipient=None)
            assert until(envelope, "native_push", end - timedelta(hours=1)) == (end if quiet else None), row
            assert until(envelope, "in_app", end - timedelta(hours=1)) is None


def test_published_configuration_annotations_include_all_new_shapes():
    from apps.integrations.notification_api_personal import PersonalSelectionView
    from apps.integrations.notification_api_channels import ChannelSettingsView
    from apps.integrations.views_timing import TimingPolicyView
    from apps.admin_api.views_platform import PlatformEmailSettingsView
    from apps.managed_hosting.views_space import SpaceInvoiceListView
    schema = SchemaGenerator(patterns=[
        path("preferences/<int:makerspace_id>", PersonalSelectionView.as_view()),
        path("channels/<int:makerspace_id>/<str:channel>", ChannelSettingsView.as_view()),
        path("timing/<int:makerspace_id>", TimingPolicyView.as_view()),
        path("platform-email", PlatformEmailSettingsView.as_view()),
        path("invoices/<int:makerspace_id>", SpaceInvoiceListView.as_view()),
    ]).get_schema(request=None, public=True)
    components = schema["components"]["schemas"]
    assert {"event_overrides", "quiet_hours", "events"} <= components["ContractSelection"]["properties"].keys()
    assert {"preferences", "platform_preferences", "platform_events"} <= components["ContractPreferences"]["properties"].keys()
    assert "transport" in components["SourceDescriptor"]["properties"]
    assert "operational_notices" in components["PlatformEmailSettings"]["properties"]
    operational = components["OperationalNoticeSettings"]["properties"]
    assert set(operational) == {"templates", "space_summaries", "cooldown_seconds", "escalation_seconds"}
    assert operational["cooldown_seconds"]["minimum"] == 3600
    assert operational["cooldown_seconds"]["maximum"] == 86400
    assert operational["space_summaries"]["additionalProperties"]["maxItems"] == 50
    assert components["SpaceHostingInvoice"]["properties"]["billing_contact_ids"]["items"]["type"] == "integer"
    options = components["TimingPolicy"]["properties"]["event_options"]
    assert set(options["properties"]) == {"reimbursement.award_reminder", "reimbursement.claim_reminder",
        "event_payout.details_reminder", "reimbursement.queue", "reimbursement.claim_submitted",
        "reimbursement.claim_appealed", "event_payout.payee_review_required"}
    for item in schema["paths"].values():
        for verb, operation in item.items():
            if verb not in {"get", "put", "patch"}:
                continue
            assert {"200", "401", "403"} <= operation["responses"].keys()
            assert operation["security"]
            if verb != "get":
                assert "400" in operation["responses"]
                assert "requestBody" in operation
