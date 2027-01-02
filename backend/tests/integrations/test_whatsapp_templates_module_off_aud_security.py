"""aud-security F11: the template reads close with the messaging modules, like the rest of the family."""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from tests.return_helpers import make_member
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("name", ["whatsapp-template-list", "whatsapp-template-catalog"])
def test_reads_answer_module_disabled(name):
    space = make_space("wa-templates-off")
    manager = make_member("wa-templates-manager", space)  # a staff-track manager
    space.enabled_modules = [key for key in space.enabled_modules if key not in ("sms", "whatsapp")]
    space.save(update_fields=["enabled_modules"])
    api = APIClient()
    api.force_authenticate(manager)
    response = api.get(reverse(name, kwargs={"makerspace_id": space.pk}))
    assert response.status_code == 404 and response.json()["code"] == "module_disabled"
