"""Regressions for profile visibility, activity and staff-origin resolution."""
import logging
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.test import RequestFactory
from django.utils import timezone

from apps.events import speaker_history
from apps.makerspaces import (
    origin_scope, profile_activity_public, profile_github_tasks, profile_images, public_profile_projection,
)
from apps.makerspaces.models import AccountProfile, Makerspace
from apps.makerspaces.profile_activity_sources import ActivityMilestone, activity_sources
from apps.makerspaces.profile_directory import directory
from apps.makerspaces.profile_history_speaking import speaking_contributions
from tests.makerspaces.l4_helpers import member
from tests.return_helpers import make_space


@pytest.mark.django_db
def test_staff_origin_only_checks_the_matching_domain(settings, monkeypatch):
    settings.PLATFORM_STAFF_ORIGINS = ["https://staff.example.test"]
    tenants = [
        Makerspace.objects.create(
            name=f"Origin lab {index}", slug=f"origin-lab-{index}",
            frontend_domain=f"lab-{index}.example.test", frontend_domain_status="verified",
        )
        for index in range(4)
    ]
    resolve_origins = Mock(wraps=origin_scope.makerspace_staff_origins)
    monkeypatch.setattr(origin_scope, "makerspace_staff_origins", resolve_origins)
    factory = RequestFactory()
    tenant = tenants[-1]

    origin = f"https://{tenant.frontend_domain}"
    assert origin_scope.staff_origin_scope(factory.get("/", HTTP_ORIGIN=origin)) == tenant.pk
    assert [call.args[0].pk for call in resolve_origins.call_args_list] == [tenant.pk]
    resolve_origins.reset_mock()
    platform_request = factory.get("/", HTTP_ORIGIN=settings.PLATFORM_STAFF_ORIGINS[0])
    assert origin_scope.staff_origin_scope(platform_request) is origin_scope.NO_STAFF_ORIGIN_SCOPE
    resolve_origins.assert_not_called()

    tenant.frontend_domain_status = "pending"
    tenant.save(update_fields=["frontend_domain_status"])
    assert origin_scope.staff_origin_scope(factory.get("/", HTTP_ORIGIN=origin)) is origin_scope.NO_STAFF_ORIGIN_SCOPE


def test_related_bucket_can_supply_origin_scope_and_retired_print_requests_cannot():
    bucket = SimpleNamespace(makerspace_id=23)
    assert origin_scope._object_makerspace_id(SimpleNamespace(bucket=bucket)) == 23
    assert origin_scope._object_makerspace_id(SimpleNamespace(print_request=bucket)) is None


def test_legacy_profile_projection_helpers_are_removed():
    assert callable(public_profile_projection.public_project)
    for name in ("public_profile_payload", "_vouches", "public_projects", "public_events"):
        assert not hasattr(public_profile_projection, name)


@pytest.mark.django_db
def test_member_directory_counts_hidden_members_independently_of_search():
    space = make_space("directory-visibility")
    hidden = member("directory-hidden", space)
    visible = member("directory-visible", space)
    AccountProfile.objects.update_or_create(
        user=hidden.user, defaults={"is_visible": False, "institution": "Zed Univ"},
    )
    AccountProfile.objects.update_or_create(
        user=visible.user, defaults={"is_visible": True, "institution": "Visible College"},
    )

    assert directory(space, "Zed") == directory(space, "Nomatch") == {"members": [], "hidden_count": 1}
    result = directory(space, "Visible College")
    assert result["hidden_count"] == 1
    assert [row["membership_id"] for row in result["members"]] == [visible.pk]


def test_completed_listed_event_still_appears_in_speaking_history(monkeypatch):
    space = Makerspace(enabled_modules=["events"])
    profile = SimpleNamespace(membership=SimpleNamespace(user=object(), makerspace=space))
    event = SimpleNamespace(status="completed", is_public=True, listing="listed", page_state="live", makerspace=space)
    row = SimpleNamespace(event=event, occurred_at=timezone.now() - timedelta(days=1))
    monkeypatch.setattr(speaker_history, "contributions_for", lambda user, makerspace: [row])

    assert speaking_contributions(profile) == [row]
    event.listing = "unlisted"
    assert speaking_contributions(profile) == []


@pytest.mark.django_db
def test_github_refresh_logs_traceback_and_gate_skips(monkeypatch, caplog):
    space = make_space("github-calendar-log")
    membership = member("github-calendar-log", space)
    profile, _ = AccountProfile.objects.update_or_create(
        user=membership.user, defaults={"is_visible": True, "show_activity_graph": True, "github_username": "octocat"},
    )
    monkeypatch.setattr(profile_github_tasks, "configured", lambda: True)
    monkeypatch.setattr(profile_images, "home_space", lambda user: space)
    failure = RuntimeError("calendar refresh failed")
    refresh = Mock(side_effect=failure)
    monkeypatch.setattr(profile_github_tasks, "refresh_calendar", refresh)
    caplog.set_level(logging.INFO, logger=profile_github_tasks.__name__)

    profile_github_tasks.refresh_public_calendars()

    refresh.assert_called_once_with(profile.pk)
    record, = [row for row in caplog.records if row.message == "public_profile.github_refresh_failed"]
    assert record.exc_info and record.exc_info[1] is failure
    summary, = [row for row in caplog.records if row.message == "public_profile.github_refresh_finished"]
    assert summary.skipped == 0


def test_account_projects_run_once_at_the_first_eligible_space(monkeypatch):
    now = timezone.now()
    enabled = Makerspace(enabled_modules=["membership"])
    disabled = Makerspace(enabled_modules=[])
    scopes = [SimpleNamespace(membership=SimpleNamespace(makerspace=space))
              for space in (disabled, enabled, enabled)]
    account = SimpleNamespace(user=object(), show_activity_graph=True, show_projects=True)
    project_source = next(source for source in activity_sources() if source.family == "projects")
    milestones = Mock(return_value=[ActivityMilestone("project-1", now)])
    monkeypatch.setattr(profile_activity_public, "activity_sources",
                        lambda: [replace(project_source, milestones=milestones)])
    monkeypatch.setattr(profile_activity_public, "scopes_for", lambda _: scopes)
    monkeypatch.setattr(profile_images, "home_space", lambda _: None)

    day = now.date().isoformat()
    result = profile_activity_public.daily_activity(account, {"from": day, "to": day})

    assert milestones.call_count == 1
    assert milestones.call_args.args[0] is scopes[1]
    assert result["days"] == [{"date": now.date(), "count": 1, "families": {"projects": 1}}]
