import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.presence.models_anthias import SpaceNowConfig
from tests.return_helpers import authenticated_client, make_member, make_space

pytestmark = pytest.mark.django_db


def test_staff_cannot_save_an_empty_public_page_section_list():
    space = make_space("fp2-now-sections")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"presence"})
    space.save(update_fields=["enabled_modules"])
    row = SpaceNowConfig.objects.create(makerspace=space, sections=["events"])
    client = authenticated_client(make_member("fp2-now-manager", space))

    response = client.put(reverse("admin-presence-now-config", args=[space.pk]), {"sections": []}, format="json")
    assert response.status_code == 400
    assert response.data == {"code": "sections_required", "detail": "Choose at least one section, or turn the public page off."}
    row.refresh_from_db()
    assert row.sections == ["events"]
    assert not AuditLog.objects.filter(makerspace=space, action="presence.now_config_updated").exists()
