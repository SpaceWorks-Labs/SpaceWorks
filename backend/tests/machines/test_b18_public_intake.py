"""backend-B18 F8: public machine intake follows the public site switch."""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from tests.machines.eta_helpers import world

pytestmark = pytest.mark.django_db


def test_material_intake_follows_the_public_site_switch():
    w = world("b18-public")
    machine = w.machines[0]
    machine.is_public = True
    machine.save(update_fields=["is_public"])
    w.space.public_inventory_enabled, w.space.public_site_enabled = False, True
    w.space.save(update_fields=["public_inventory_enabled", "public_site_enabled"])
    url = reverse("public-machine-intake", args=[w.space.slug, w.kind.pk])
    assert APIClient().get(url).status_code == 200
