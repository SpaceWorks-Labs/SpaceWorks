"""Round 30 shard 09 (decisions 627, 760, 1012): the tenant page builder's unattached-asset sweep (``makerspaces.public_page_asset_cleanup``), on the ``tests/public_pages/test_l1_assets.py`` world.

* ``public_page_asset_cleanup.collect_unattached``  an unreferenced page asset is swept from ``created_at + 24 h`` (ELAPSED hours, inclusive; one microsecond earlier it survives). Asset rows are immutable in
  the database, so the CLOCK is moved relative to the real ``created_at`` (same recipe as ``tests/comp4/test_notice_image.py``); the premise is an elapsed duration, so the five scenarios share the instants.
"""
from datetime import timedelta
from uuid import uuid4

from django.conf import settings as django_settings

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def collect(case, patch):
    from apps.makerspaces import public_page_assets as assets
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.models_page_cleanup import PublicPageObjectCleanup
    from apps.makerspaces.models_public_pages import MakerspacePublicPageAsset
    from apps.makerspaces.public_page_asset_cleanup import collect_unattached
    from tests.events.collab_helpers import make_staff
    from tests.public_pages.test_l1_assets import picture
    patch.setattr(django_settings, "INFRA_HOSTS", ["testserver", "localhost"], raising=False)
    patch.setattr(django_settings, "PUBLIC_APP_BASE_URL", "http://testserver", raising=False)
    objects, freed = {}, []
    patch.setattr(assets.website_assets, "_put", lambda name, data, mime: objects.update({name: data}))
    patch.setattr(assets.website_assets, "delete_object", lambda name: objects.pop(name, None) is not False)
    patch.setattr(assets.limits, "add_storage", lambda owner, size: None)
    patch.setattr(assets.limits, "free_storage", lambda owner, size: freed.append(size))
    space = Makerspace.objects.create(name="Page lab", slug="r30pg-" + uuid4().hex[:10])
    staff = make_staff(space)
    result = assets.upload("makerspace", space.pk, actor=staff, version=0, file=picture(), alt_text="Workbench")
    born = MakerspacePublicPageAsset.objects.get(pk=result["asset"]["id"]).created_at
    day = timedelta(hours=24)
    object_key = MakerspacePublicPageAsset.objects.get(pk=result["asset"]["id"]).object_key
    for at, removed in ((born + day - EDGE, 0), (born + day, 1)):
        freeze(patch, at)
        assert collect_unattached("makerspace", space.pk) == removed, (case.name, at)
        assert MakerspacePublicPageAsset.objects.filter(pk=result["asset"]["id"]).exists() is (not removed), (case.name, at)
        if removed:  # the sweep journals the bytes for deletion, due at the clock instant (keyed by object key, so an earlier upload journal row is updated in place)
            job = PublicPageObjectCleanup.objects.get(object_key=object_key)
            assert (job.owner_kind, job.owner_id, job.due_at, job.completed_at) == ("makerspace", space.pk, at, None), (case.name, at)


CASES = {key("makerspaces.public_page_asset_cleanup", "collect_unattached"): collect}
TRANSACTIONAL_CASES = set(CASES)
