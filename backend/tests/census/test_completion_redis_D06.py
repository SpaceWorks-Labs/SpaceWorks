"""Lost live hints cannot roll back a successful category or its immutable audit."""
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils.text import slugify
from redis.exceptions import BusyLoadingError, ConnectionError, InvalidResponse, TimeoutError

from apps.audit.models import AuditLog
from apps.inventory.models import Category
from apps.operations import live
from tests.census.adapters.serializer_factory_D06 import World, prepare
from tests.census.cases_census_D06 import sites_for
from tests.census.faults_census_D06 import FAULTS, PRIVATE, assert_sanitized

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_inventory, pytest.mark.area_notifications]
OWNERS = {"apps/operations/live.py": ("publish",)}


@pytest.mark.parametrize("site", sites_for("redis_live_completion"), ids=lambda site: site.key)
@pytest.mark.parametrize("fault", FAULTS)
def test_live_redis_failure_preserves_committed_category_and_audit(
        site, fault, settings, monkeypatch, caplog, django_capture_on_commit_callbacks):
    settings.LIVE_REDIS_URL = "redis://provider.invalid/0"
    sdk = Mock()
    sdk.publish.side_effect = {"timeout": TimeoutError, "connection": ConnectionError,
        "http_503": BusyLoadingError, "malformed": InvalidResponse}[fault](PRIVATE)
    monkeypatch.setattr(live, "redis_client", lambda: sdk)
    world = World.seed()
    request = prepare(reverse("admin-categories", kwargs={"makerspace_id": world.space.pk}), "POST", world)
    before_ids = set(AuditLog.objects.values_list("pk", flat=True))
    before_count = Category.objects.filter(makerspace=world.space).count()
    with django_capture_on_commit_callbacks(execute=True):
        response = request.send()
    assert (response.status_code, response.data.get("code")) == (201, None)
    category = Category.objects.get(pk=response.data["id"], makerspace=world.space)
    assert (category.name, category.slug) == (request.body["name"], slugify(request.body["name"]))
    assert Category.objects.filter(makerspace=world.space).count() == before_count + 1
    assert list(AuditLog.objects.exclude(pk__in=before_ids).values("action", "makerspace_id", "actor_id")) == [{
        "action": "category.created", "makerspace_id": world.space.pk, "actor_id": world.actor.pk}]
    assert sdk.publish.call_count == 2
    assert [(r.getMessage(), r.__dict__.get("channel")) for r in caplog.records if r.name == live.__name__] == [
        ("live_publish_failed", live.makerspace_channel(world.space.pk)),
        ("live_publish_failed", live.user_channel(world.actor.pk))]
    assert_sanitized(caplog.records)
