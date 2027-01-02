"""GAP-MEMBER2C (decisions 1169, 1174): chat message templates, the space editor and the superadmin console, live and closed.

* the superadmin adds, changes and removes a template (one `chat_template.saved` row per write, one deleted row);
* CLOSED: a removed template is exactly 404 for PATCH and for a second DELETE, and the second delete audits nothing;
  an unknown space is 404; a Space Manager is refused 403 on the superadmin path; an archived space answers its own
  manager's add exactly like an unknown space (404, same body) and writes nothing.
"""
import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.integrations.models_chat_templates import ChatTemplate
from apps.makerspaces.models import Makerspace
from tests.r2_superadmin_local.helpers import api, manager, space, superadmin

pytestmark = pytest.mark.django_db
BODY = {"feature": "certifications", "event": "expiring", "text_body": "Training at {{ makerspace.name }}", "is_active": True}
MISSING = 987654


@pytest.fixture
def root():
    cache.clear()
    return superadmin("gm2c-chat-root")


def _platform(lab):
    return f"/api/v1/admin/platform/spaces/{lab.pk}/chat-templates"


def _platform_one(lab, pk):
    return f"/api/v1/admin/platform/spaces/{lab.pk}/chat-templates/{pk}"


def _own(lab):
    return f"/api/v1/admin/makerspace/{lab.pk}/chat-templates"


def _own_one(lab, pk):
    return f"/api/v1/admin/makerspace/{lab.pk}/chat-templates/{pk}"


def _audits(action):
    return AuditLog.objects.filter(action=action).count()


def test_the_superadmin_adds_changes_and_removes_a_template_and_a_removed_one_is_404(root):
    lab = space("gm2c-chat-platform")
    client = api(root)
    created = client.post(_platform(lab), BODY, format="json")
    assert created.status_code == 201, created.json()
    pk = created.json()["id"]
    changed = client.patch(_platform_one(lab, pk), {"is_active": False}, format="json")
    assert (changed.status_code, changed.json()["is_active"]) == (200, False)
    assert _audits("chat_template.saved") == 2
    assert client.delete(_platform_one(lab, pk)).status_code == 204
    assert client.patch(_platform_one(lab, pk), {"is_active": True}, format="json").status_code == 404
    assert client.delete(_platform_one(lab, pk)).status_code == 404
    assert _audits("chat_template.deleted") == 1 and not ChatTemplate.objects.filter(pk=pk).exists()
    assert client.post(_platform(Makerspace(pk=MISSING)), BODY, format="json").status_code == 404


def test_a_space_manager_is_refused_on_the_superadmin_path_and_an_archived_space_refuses_its_own_manager(root):
    lab = space("gm2c-chat-own")
    boss = api(manager(lab))
    row = ChatTemplate.objects.create(makerspace=lab, feature="certifications", event="expiring", text_body="x")
    assert boss.post(_platform(lab), BODY, format="json").status_code == 403
    assert boss.delete(_platform_one(lab, row.pk)).status_code == 403
    assert ChatTemplate.objects.filter(pk=row.pk).exists()
    edited = boss.patch(_own_one(lab, row.pk), {"is_active": False}, format="json")
    assert (edited.status_code, edited.json()["is_active"]) == (200, False)
    assert boss.delete(_own_one(lab, row.pk)).status_code == 204
    assert boss.delete(_own_one(lab, row.pk)).status_code == 404
    assert _audits("chat_template.deleted") == 1
    kept = ChatTemplate.objects.create(makerspace=lab, feature="certifications", event="expiring", text_body="kept")
    Makerspace.objects.filter(pk=lab.pk).update(archived_at=timezone.now())
    assert boss.patch(_own_one(lab, kept.pk), {"is_active": False}, format="json").status_code == 404
    assert boss.delete(_own_one(lab, kept.pk)).status_code == 404
    kept.refresh_from_db()
    assert kept.is_active is True and _audits("chat_template.deleted") == 1
    ChatTemplate.objects.filter(pk=kept.pk).delete()
    closed = boss.post(_own(lab), BODY, format="json")
    unknown = boss.post(_own(Makerspace(pk=MISSING)), BODY, format="json")
    assert (closed.status_code, closed.json()) == (unknown.status_code, unknown.json()) == (404, unknown.json())
    assert not ChatTemplate.objects.exists() and _audits("chat_template.saved") == 1  # the one live PATCH above; the refused add and edit wrote none


def test_both_lists_carry_the_choices_the_editor_offers(root):
    """screens-04 F22: feature and event come from the server, never from free text."""
    lab = space("gm2c-chat-choices")
    for client, path in ((api(root), _platform(lab)), (api(manager(lab)), _own(lab))):
        page = client.get(path).json()
        assert {"feature": "certifications", "event": "expiring"} in page["choices"]
        assert page["count"] == 0
