"""Regression coverage for public page sections and cleanup isolation."""
from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.makerspaces import public_page_asset_cleanup as cleanup
from apps.makerspaces import public_page_services, views_public_plans
from apps.makerspaces.models import MakerspacePublicPage, MembershipPlan
from apps.makerspaces.models_page_cleanup import PublicPageObjectCleanup
from apps.makerspaces.module_install import install_module
from apps.makerspaces.public_page_plans import plan_cards
from tests.public_pages.test_feat_publicpage import doc, section
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("disabled", ["public_inventory", "loans.enabled"])
def test_published_page_stays_available_when_inventory_counts_are_off(page_owner, disabled):
    space, actor = page_owner
    space.public_site_enabled = space.public_inventory_enabled = True
    space.enabled_modules = sorted(set(space.enabled_modules) | {"public_inventory"})
    space.enabled_features = sorted(set(space.enabled_features) | {"loans.enabled"})
    space.save(update_fields=["public_site_enabled", "public_inventory_enabled", "enabled_modules", "enabled_features"])
    state = public_page_services.change_handle("makerspace", space.pk, actor=actor, version=0, handle="counts.lab")
    document = doc(
        section("stats", {"title": "Stock totals", "show_public_inventory_units": True,
                          "show_published_event_count": False, "publish_public_member_count": False}),
        section("live_counts", {"title": "Stock now", "show_items_available": True,
                                "show_members": False, "show_events_this_month": False}),
    )
    state = public_page_services.save("makerspace", space.pk, actor=actor, version=state["version"], document=document)
    public_page_services.publish("makerspace", space.pk, actor=actor, version=state["version"],
                                 draft_revision_id=state["draft_revision_id"])

    client = APIClient()
    url = f"/api/v1/public/{space.slug}/page/"
    opened = client.get(url)
    assert opened.status_code == 200, opened.data
    assert {"stats", "live_counts"} <= {item["type"] for item in opened.data["sections"]}

    field = "enabled_modules" if disabled == "public_inventory" else "enabled_features"
    setattr(space, field, [key for key in getattr(space, field) if key != disabled])
    space.save(update_fields=[field])
    closed = client.get(url)

    assert closed.status_code == 200, closed.data
    assert closed.data["publication_token"] == opened.data["publication_token"]
    assert not {"stats", "live_counts"} & {item["type"] for item in closed.data["sections"]}


def test_page_asset_sweep_processes_due_bytes_after_a_collection_failure(monkeypatch):
    failing, healthy = make_space("page-owner-failing"), make_space("page-owner-healthy")
    MakerspacePublicPage.objects.create(makerspace=failing)
    healthy_page = MakerspacePublicPage.objects.create(makerspace=healthy)
    key = f"pages/makerspaces/{healthy.pk}/{healthy_page.pk}/orphan.webp"
    pending = PublicPageObjectCleanup.objects.create(
        owner_kind="makerspace", owner_id=healthy.pk, page_id=healthy_page.pk, object_key=key,
        size_bytes=4, storage_accounted=False, due_at=timezone.now() - timedelta(minutes=1),
    )
    collect = cleanup.collect_unattached

    def collect_page(kind, owner_id):
        if kind == "makerspace" and owner_id == failing.pk:
            raise RuntimeError("unable to collect one page")
        return collect(kind, owner_id)

    monkeypatch.setattr(cleanup, "collect_unattached", collect_page)
    delete_object = Mock(return_value=True)
    monkeypatch.setattr(cleanup.website_assets, "delete_object", delete_object)

    assert cleanup.sweep(limit=1) == {"deleted": 1, "skipped": 0, "failed": 1}
    pending.refresh_from_db()
    assert pending.completed_at is not None
    assert [call.args[0] for call in delete_object.call_args_list] == [f"staging/{key}", key]


def test_plan_cards_render_without_the_public_view_render_helper(monkeypatch):
    space = make_space("standalone-plan-render")
    install_module(space, "membership")
    space.refresh_from_db()
    space.enabled_features = sorted(set(space.enabled_features) | {"membership.public_plans"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    plan = MembershipPlan.objects.create(makerspace=space, name="Monthly", interval="monthly", is_public=True)
    monkeypatch.setattr(views_public_plans, "_render", Mock(side_effect=AssertionError("View renderer used")),
                        raising=False)

    result = plan_cards(space, "Join")

    assert result["count"] == 1
    assert result["results"][0]["id"] == plan.pk
    assert result["results"][0]["join_mode"] == "approval"
    assert result["results"][0]["join_order"] == "form_first"
