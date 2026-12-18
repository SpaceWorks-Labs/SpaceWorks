"""The shared input factory must drive real browser/native staff mutations."""
import pytest
from django.urls import reverse
from django.utils.text import slugify

from apps.audit.models import AuditLog
from apps.inventory.models import Category
from tests.census.adapters.serializer_factory_D06 import World, prepare

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_inventory, pytest.mark.area_mobile,
              pytest.mark.area_api_contract]


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_factory_derives_valid_category_body_and_keeps_real_audit(transport):
    world = World.seed()
    path = reverse("admin-categories", kwargs={"makerspace_id": world.space.pk})
    prepared = prepare(path, "POST", world, transport=transport)
    before_ids = set(AuditLog.objects.values_list("pk", flat=True))
    before_count = Category.objects.filter(makerspace=world.space).count()
    response = prepared.send()
    assert (response.status_code, response.data.get("code")) == (201, None), response.data
    category = Category.objects.get(pk=response.data["id"], makerspace=world.space)
    assert (category.name, category.slug) == (prepared.body["name"], slugify(prepared.body["name"]))
    assert Category.objects.filter(makerspace=world.space).count() == before_count + 1
    assert list(AuditLog.objects.exclude(pk__in=before_ids).values(
        "action", "makerspace_id", "actor_id")) == [{
            "action": "category.created", "makerspace_id": world.space.pk, "actor_id": world.actor.pk}]
