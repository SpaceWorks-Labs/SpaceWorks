"""GAP-MACH3 (decisions 1150/1169): the live and closed state of every space-control route.

One test per (route, state): a live object is acted on with the exact effect, a closed one is refused with the
exact typed 409 code (or the exact 400 field key) and nothing changes. State vocabulary: an active space, a
suspended (paused) space, a read-only space, an archived space, a scheduled space; an announcement live or
cancelled; a hosting request submitted or already decided.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.hosting_requests.models import HostingRequest
from apps.makerspaces.models import Makerspace
from apps.space_controls.models import PlatformAnnouncement, SpaceControlState
from tests.hosting_requests.helpers import public_row

from .helpers import REASON, api, control, manager, member, space, superadmin

pytestmark = pytest.mark.django_db
HOSTING = "/api/v1/admin/platform/hosting-requests"
NOTICES = "/api/v1/admin/platform/announcements"


@pytest.fixture
def w(mailbox):
    lab = space("gmach3-lab")
    return type("W", (), dict(lab=lab, root=superadmin("gmach3-root"), boss=manager(lab), mail=mailbox))


def _conflict(response, code):
    assert response.status_code == 409, response.content
    assert response.json()["code"] == code


def _state(w):
    return SpaceControlState.objects.get(makerspace=w.lab)


def _life(w):
    w.lab.refresh_from_db()
    return w.lab.lifecycle_state


def _archive(w):
    assert control(w.root, w.lab, "archive").status_code == 200


def _when(days=10):
    return (timezone.now() + timedelta(days=days)).isoformat()


# --- suspend / unsuspend --------------------------------------------------------------------------------------
def test_suspend_live_pauses_the_space_and_audits_once(w):
    response = control(w.root, w.lab, "suspend", {"reason": REASON})
    assert response.status_code == 200 and response.json()["state"] == "suspended"
    assert _life(w) == Makerspace.LifecycleState.SUSPENDED
    assert AuditLog.objects.filter(action="space_control.suspended", makerspace=w.lab).count() == 1


def test_suspend_refuses_an_archived_and_an_already_paused_space(w):
    control(w.root, w.lab, "suspend", {"reason": REASON})
    _conflict(control(w.root, w.lab, "suspend", {"reason": REASON}), "space_not_active")
    assert AuditLog.objects.filter(action="space_control.suspended", makerspace=w.lab).count() == 1
    other = space("gmach3-arch")
    assert control(w.root, other, "archive").status_code == 200
    _conflict(control(w.root, other, "suspend", {"reason": REASON}), "space_not_active")


def test_unsuspend_live_restores_the_space_and_a_second_unblock_is_refused(w):
    control(w.root, w.lab, "suspend", {"reason": REASON})
    response = control(w.root, w.lab, "unsuspend")
    assert response.status_code == 200 and response.json()["state"] == "active"
    assert _life(w) == Makerspace.LifecycleState.ACTIVE and _state(w).suspended_at is None
    _conflict(control(w.root, w.lab, "unsuspend"), "space_not_suspended")
    assert AuditLog.objects.filter(action="space_control.unsuspended", makerspace=w.lab).count() == 1


# --- read-only / lift -----------------------------------------------------------------------------------------
def test_read_only_live_turns_it_on_and_refuses_a_repeat(w):
    response = control(w.root, w.lab, "read-only", {"reason": REASON})
    assert response.status_code == 200 and response.json()["state"] == "read_only"
    assert _state(w).read_only_at is not None
    _conflict(control(w.root, w.lab, "read-only", {"reason": REASON}), "space_already_read_only")
    assert AuditLog.objects.filter(action="space_control.read_only_enabled", makerspace=w.lab).count() == 1


def test_read_only_refuses_an_archived_space(w):
    _archive(w)
    _conflict(control(w.root, w.lab, "read-only", {"reason": REASON}), "space_not_active")
    assert not SpaceControlState.objects.filter(makerspace=w.lab, read_only_at__isnull=False).exists()


def test_read_only_lift_live_ends_it_and_a_second_lift_is_refused(w):
    control(w.root, w.lab, "read-only", {"reason": REASON})
    response = control(w.root, w.lab, "read-only/lift")
    assert response.status_code == 200 and response.json()["state"] == "active"
    assert _state(w).read_only_at is None
    _conflict(control(w.root, w.lab, "read-only/lift"), "space_not_read_only")
    assert AuditLog.objects.filter(action="space_control.read_only_lifted", makerspace=w.lab).count() == 1


# --- schedule / cancel ----------------------------------------------------------------------------------------
def test_schedule_live_sets_an_archive_moment_and_refuses_a_second_schedule(w):
    response = control(w.root, w.lab, "schedule", {"archive_on": _when(), "purge_grace_days": 30})
    assert response.status_code == 200 and response.json()["schedule"]["archive_on"]
    assert _state(w).archive_on is not None and _state(w).purge_due_at is None
    _conflict(control(w.root, w.lab, "schedule", {"archive_on": _when(), "purge_grace_days": 30}), "schedule_exists")


def test_schedule_on_an_archived_space_takes_only_a_purge_and_refuses_an_archive_moment(w):
    _archive(w)
    bad = control(w.root, w.lab, "schedule", {"archive_on": _when(), "purge_grace_days": 5})
    assert bad.status_code == 400 and "archive_on" in bad.json()
    assert not SpaceControlState.objects.filter(makerspace=w.lab, archive_on__isnull=False).exists()
    ok = control(w.root, w.lab, "schedule", {"purge_grace_days": 5})
    assert ok.status_code == 200 and _state(w).archive_on is None and _state(w).purge_due_at is not None


def test_schedule_cancel_live_clears_it_and_with_none_is_refused(w):
    _conflict(control(w.root, w.lab, "schedule/cancel"), "no_schedule")
    control(w.root, w.lab, "schedule", {"archive_on": _when(), "purge_grace_days": 30})
    response = control(w.root, w.lab, "schedule/cancel")
    assert response.status_code == 200 and response.json()["schedule"] is None
    assert not _state(w).has_schedule
    assert AuditLog.objects.filter(action="space_control.schedule_cancelled", makerspace=w.lab).count() == 1


# --- archive / unarchive / purge ------------------------------------------------------------------------------
def test_archive_live_archives_and_a_second_archive_is_refused(w):
    response = control(w.root, w.lab, "archive")
    assert response.status_code == 200 and response.json()["state"] == "archived"
    _conflict(control(w.root, w.lab, "archive"), "space_not_active")
    assert AuditLog.objects.filter(action="makerspace.archived", makerspace=w.lab).count() == 1


def test_archive_of_a_paused_space_ends_the_pause_in_the_same_step(w):
    control(w.root, w.lab, "suspend", {"reason": REASON})
    assert control(w.root, w.lab, "archive").json()["state"] == "archived"
    assert _life(w) == Makerspace.LifecycleState.ACTIVE and _state(w).suspended_at is None


def test_unarchive_live_restores_and_an_active_space_is_refused(w):
    _conflict(control(w.root, w.lab, "unarchive"), "space_not_archived")
    _archive(w)
    response = control(w.root, w.lab, "unarchive")
    assert response.status_code == 200 and response.json()["state"] == "active"
    _conflict(control(w.root, w.lab, "unarchive"), "space_not_archived")


def test_purge_live_deletes_an_archived_space_and_an_active_one_is_refused(w):
    _conflict(control(w.root, w.lab, "purge", {"confirm_slug": w.lab.slug}), "space_not_archived")
    assert Makerspace.objects.filter(pk=w.lab.pk).exists()
    _archive(w)
    assert control(w.root, w.lab, "purge", {"confirm_slug": w.lab.slug}).status_code == 204
    assert not Makerspace.objects.filter(pk=w.lab.pk).exists()


# --- transfer ownership ---------------------------------------------------------------------------------------
def test_transfer_ownership_live_promotes_and_an_archived_space_is_refused(w):
    heir = member(w.lab, "gmach3-heir")
    other = space("gmach3-arch2")
    heir2 = member(other, "gmach3-heir2")
    assert control(w.root, other, "archive").status_code == 200
    _conflict(control(w.root, other, "transfer-ownership", {"email": heir2.email, "previous_outcome": "keep_manager"}),
              "space_not_active")
    response = control(w.root, w.lab, "transfer-ownership", {"email": heir.email, "previous_outcome": "keep_manager"})
    assert response.status_code == 200 and response.json()["status"] == "transferred"


# --- announcements --------------------------------------------------------------------------------------------
def _announce(w):
    body = {"title": "Maintenance", "body": "Planned work.", "severity": "info", "audience": "all_spaces"}
    response = api(w.root).post(NOTICES, body, format="json")
    assert response.status_code == 201, response.content
    return response.json()["id"]


def test_announcement_cancel_live_cancels_and_a_second_cancel_is_refused(w):
    pk = _announce(w)
    response = api(w.root).post(f"{NOTICES}/{pk}/cancel", {}, format="json")
    assert response.status_code == 200 and PlatformAnnouncement.objects.get(pk=pk).cancelled_at is not None
    _conflict(api(w.root).post(f"{NOTICES}/{pk}/cancel", {}, format="json"), "announcement_cancelled")
    assert AuditLog.objects.filter(action="space_control.announcement_cancelled").count() == 1


def test_cancel_announcements_admin_action_cancels_live_rows_and_reports_cancelled_ones(w, monkeypatch):
    from django.contrib import admin, messages
    from django.test import RequestFactory

    from apps.space_controls.admin import PlatformAnnouncementAdmin

    live, done = _announce(w), _announce(w)
    api(w.root).post(f"{NOTICES}/{done}/cancel", {}, format="json")
    model_admin = PlatformAnnouncementAdmin(PlatformAnnouncement, admin.site)
    sent = []
    monkeypatch.setattr(model_admin, "message_user", lambda request, message, level=None: sent.append((level, message)))
    request = RequestFactory().post("/")
    request.user = w.root
    model_admin.cancel_announcements(request, PlatformAnnouncement.objects.filter(pk__in=[live, done]).order_by("pk"))
    assert PlatformAnnouncement.objects.get(pk=live).cancelled_at is not None
    assert [level for level, _ in sent] == [messages.SUCCESS, messages.ERROR]
    assert "This announcement is already cancelled." in sent[1][1]
    assert AuditLog.objects.filter(action="space_control.announcement_cancelled").count() == 2


# --- hosting requests -----------------------------------------------------------------------------------------
@pytest.mark.usefixtures("managed")
def test_hosting_request_review_live_moves_the_row_and_a_decided_row_is_refused():
    root = superadmin("gmach3-host-root")
    changes, _ = public_row()
    rejected, _ = public_row(applicant_email="two@example.test")
    approved, _ = public_row(applicant_email="three@example.test", proposed_slug="gmach3-approved")
    note, why, keep = {"note": "Add your hours."}, {"reason": "Outside our regions."}, {"invite_manager": False}
    assert api(root).post(f"{HOSTING}/{changes.pk}/request-changes", note, format="json").json()["status"] == "changes_requested"
    assert api(root).post(f"{HOSTING}/{rejected.pk}/reject", why, format="json").json()["status"] == "rejected"
    ok = api(root).post(f"{HOSTING}/{approved.pk}/approve", keep, format="json")
    assert ok.status_code == 200 and ok.json()["request"]["status"] == "accepted"
    for row, route, body in ((rejected, "request-changes", note), (rejected, "reject", why), (rejected, "approve", keep),
                             (approved, "request-changes", note), (approved, "reject", why), (approved, "approve", keep)):
        _conflict(api(root).post(f"{HOSTING}/{row.pk}/{route}", body, format="json"), "invalid_transition")
    assert HostingRequest.objects.get(pk=rejected.pk).status == "rejected"
    assert HostingRequest.objects.get(pk=approved.pk).status == "accepted"
