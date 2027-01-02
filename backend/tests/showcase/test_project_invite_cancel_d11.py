"""D11: cancelling a pending project invitation; somebody else's answers like a missing one."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.models_showcase import ProjectInvite
from tests.return_helpers import make_user

from .conftest import client_for
from .test_directory import project

pytestmark = pytest.mark.django_db


def test_the_owner_cancels_a_pending_project_invitation(ada, grace):
    row = project(ada, "Invite to cancel")
    invite = ProjectInvite.objects.create(project=row, user=grace, invited_by=ada)
    url = reverse("member-project-pending-invite", args=[row.pk, invite.pk])
    assert client_for(ada).delete(url).status_code == 204
    assert not ProjectInvite.objects.filter(pk=invite.pk).exists()
    assert AuditLog.objects.get(action="member.project_invite_cancelled").actor_id == ada.pk


def test_somebody_elses_invitation_answers_like_a_missing_one(ada, grace):
    row = project(ada, "Not yours to cancel")
    invite = ProjectInvite.objects.create(project=row, user=grace, invited_by=ada)
    client = client_for(make_user("d11-invite-outsider", access_status="active"))
    theirs = client.delete(reverse("member-project-pending-invite", args=[row.pk, invite.pk]))
    missing = client.delete(reverse("member-project-pending-invite", args=[row.pk, invite.pk + 1000]))
    assert theirs.status_code == missing.status_code == 404
    assert theirs.data == missing.data
    assert ProjectInvite.objects.filter(pk=invite.pk).exists()
