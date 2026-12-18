from datetime import date
from unittest.mock import Mock

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces import account_profile, account_profile_read
from apps.makerspaces.account_profile_account_merge import merge_profiles
from apps.makerspaces.models_account_profile import AccountProfile, AccountProject, AccountTimelineEntry
from apps.makerspaces.models_profiles import MemberProfile
from apps.makerspaces.models_showcase import ProjectImage


@pytest.mark.django_db
def test_profile_creation_retries_all_writes_after_failure(membership, monkeypatch):
    user = membership.user
    original_record = account_profile.audit.record

    def fail_profile_audit(*args, **kwargs):
        if args[1] == "member.profile_opened":
            raise RuntimeError("audit unavailable")
        return original_record(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(account_profile.audit, "record", fail_profile_audit)
        with pytest.raises(RuntimeError, match="audit unavailable"):
            account_profile.account_profile_for(user)

    assert not AccountProfile.objects.filter(user=user).exists()
    assert not MemberProfile.objects.filter(membership=membership).exists()
    account_profile.account_profile_for(user)
    assert AccountProfile.objects.filter(user=user, open_notice_pending=True).count() == 1
    assert MemberProfile.objects.filter(membership=membership).count() == 1
    assert AuditLog.objects.filter(actor=user, action="member.profile_opened").count() == 1


@pytest.mark.django_db
def test_profile_merge_preserves_projects_and_fills_remaining_timeline_slots():
    source = AccountProfile.objects.create(user=User.objects.create_user(username="profile-source"),
                                           languages=["French", "french"])
    survivor = AccountProfile.objects.create(user=User.objects.create_user(username="profile-survivor"))
    project = AccountProject.objects.create(profile=source, title="Project", status="completed",
                                            finished_on=date(2025, 1, 2))
    image = ProjectImage.objects.create(project=project, image_key="account/source/gallery.png")
    AccountProject.objects.create(profile=source, title="project")
    start = date(2025, 1, 1)
    AccountTimelineEntry.objects.bulk_create([
        AccountTimelineEntry(profile=survivor, kind="experience", title=f"Entry {index}", start=start)
        for index in range(99)
    ])
    for title in ("Entry 0", "New entry"):
        AccountTimelineEntry.objects.create(profile=source, kind="experience", title=title, start=start)

    assert merge_profiles(source.user_id, survivor.user_id) is True
    survivor.refresh_from_db()
    project.refresh_from_db()
    image.refresh_from_db()
    assert survivor.languages == ["French"]
    assert survivor.timeline.count() == 100
    assert survivor.timeline.filter(title="New entry").exists()
    assert list(survivor.projects.values_list("pk", flat=True)) == [project.pk]
    assert (project.status, project.finished_on) == ("completed", date(2025, 1, 2))
    assert image.project_id == project.pk


@pytest.mark.django_db
def test_timeline_get_reads_without_locking_the_profile(membership):
    profile = AccountProfile.objects.create(user=membership.user)
    entry = AccountTimelineEntry.objects.create(profile=profile, kind="education", title="Lab", start=date(2025, 1, 1))
    client = APIClient()
    client.force_authenticate(user=membership.user)
    url = f"/api/v1/member/makerspaces/{membership.makerspace_id}/profile/timeline/{entry.pk}"
    with CaptureQueriesContext(connection) as queries:
        response = client.get(url)

    assert response.status_code == 200
    assert response.data["id"] == entry.pk
    assert not any("FOR UPDATE" in query["sql"].upper() for query in queries if "accountprofile" in query["sql"])


def test_profile_links_skip_non_text_legacy_values():
    rows = [{"url": 17}, {"url": None}, {"url": "https://example.test", "label": "Work"}]
    assert account_profile_read.https_links(rows) == [{"url": "https://example.test", "kind": "Work"}]


@pytest.mark.django_db
def test_profile_payload_uses_one_github_verification_result(membership, monkeypatch):
    profile = AccountProfile.objects.create(user=membership.user, github_username="maker", github_contributions=5)
    verified = Mock(side_effect=[True, False])
    monkeypatch.setattr(account_profile_read, "_github_verified", verified)
    payload = account_profile_read.build_payload(profile, "owner")

    assert payload["github_verified"] is True
    assert payload["github_contributions"] == 5
    assert payload["certifications"] == []
    verified.assert_called_once_with(profile, True)
