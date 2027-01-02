"""backend-reds-2-r2 F3 on PostgreSQL: the webhook payload version default is proven by the API, not by the view's text.

A PUT that leaves ``payload_version`` out keeps an opted-in version 2; a POST that leaves it out stores version 1.
"""
import pytest
from django.urls import reverse

from apps.integrations.models_destinations import NotificationDestination
from tests.return_helpers import authenticated_client, make_member, make_space

pytestmark = pytest.mark.django_db


def _manager(slug, settings):
    settings.MANAGED_PLANS_ENABLED = False
    space = make_space(slug)
    space.enabled_modules = sorted(set(space.enabled_modules) | {"webhook", "notifications"})
    space.save(update_fields=["enabled_modules"])
    return space, authenticated_client(make_member(f"{slug}-manager", space))


def test_a_post_without_a_version_stores_version_one(settings):
    space, client = _manager("whv-post", settings)
    created = client.post(reverse("admin-notification-destinations", args=[space.pk]),
                          {"channel": "webhook", "label": "Ops", "webhook_url": "https://8.8.8.8/hooks"}, format="json")
    assert created.status_code == 201, created.data
    assert NotificationDestination.objects.get(pk=created.data["id"]).payload_version == 1


def test_a_put_without_a_version_keeps_an_opted_in_version_two(settings):
    space, client = _manager("whv-put", settings)
    created = client.post(reverse("admin-notification-destinations", args=[space.pk]),
                          {"channel": "webhook", "label": "Ops", "webhook_url": "https://8.8.8.8/hooks", "payload_version": 2},
                          format="json")
    assert created.status_code == 201, created.data
    assert NotificationDestination.objects.get(pk=created.data["id"]).payload_version == 2
    renamed = client.put(reverse("admin-notification-destination-detail", args=[space.pk, created.data["id"]]),
                         {"channel": "webhook", "label": "Renamed"}, format="json")
    assert renamed.status_code == 200, renamed.data
    stored = NotificationDestination.objects.get(pk=created.data["id"])
    assert (stored.label, stored.payload_version) == ("Renamed", 2)
