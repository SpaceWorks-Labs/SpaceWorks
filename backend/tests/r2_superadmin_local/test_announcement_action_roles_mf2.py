"""MACH-FINISH-2 (decision 1231): who may run the /control/ `cancel_announcements` action.

An anonymous caller is sent to the control login and a plain member and a space manager are refused 403, with the
announcement left live (the shared `refused_everywhere` check). The control: the superadmin's model-admin action
really cancels it, so the refusals are about the role and not about a broken action.
"""
import pytest
from django.contrib import admin
from django.test import RequestFactory

from apps.space_controls.admin import PlatformAnnouncementAdmin
from apps.space_controls.models import PlatformAnnouncement

from .helpers import api, space, superadmin
from .rcp_control import refused_everywhere

pytestmark = pytest.mark.django_db
NOTICES = "/api/v1/admin/platform/announcements"
ACTION = "cancel_announcements"


def _live_announcement(root):
    body = {"title": "Maintenance", "body": "Planned work.", "severity": "info", "audience": "all_spaces"}
    response = api(root).post(NOTICES, body, format="json")
    assert response.status_code == 201, response.content
    return response.json()["id"]


def test_only_a_superadmin_runs_cancel_announcements():
    root = superadmin("mf2-ann-root")
    pk = _live_announcement(root)
    refused_everywhere("space_controls.platformannouncement", ACTION, [pk], space("mf2-ann-lab"),
                       lambda: list(PlatformAnnouncement.objects.values_list("pk", "cancelled_at")))
    assert PlatformAnnouncement.objects.get(pk=pk).cancelled_at is None
    request = RequestFactory().post("/")
    request.user = root
    model_admin = PlatformAnnouncementAdmin(PlatformAnnouncement, admin.site)
    model_admin.message_user = lambda *args, **kwargs: None
    model_admin.cancel_announcements(request, PlatformAnnouncement.objects.filter(pk=pk))
    assert PlatformAnnouncement.objects.get(pk=pk).cancelled_at is not None
