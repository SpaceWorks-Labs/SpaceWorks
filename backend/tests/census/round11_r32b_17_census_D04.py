"""Round 32 lane B shard 17 (decisions 627, 760, 1016): tenant page builder image upload lease (ELAPSED hours), on the ``tests/public_pages/test_l1_assets.py`` world used by ``round11_r30_09``.

* ``makerspaces.public_page_assets.upload``  the upload reserves its bytes for one hour and, once the asset row is attached, extends the cleanup lease to exactly 24 elapsed hours after the call
  (``PublicPageObjectCleanup.due_at = now + 24 h``, still not completed).
* ``separability.equipment_context_bridge.event_return_due``  a linked event's due-back (``ends_at`` + return hours) is offered only while ``due > issued_at`` (strict): at ``issued_at = due - 1us`` it is returned,
  at ``issued_at = due`` it is ``None`` (the core loan-days policy stays); with 6 return hours the due moves to ``ends_at + 6 h``. World: ``tests/events/test_event_equipment_221b.py``.
"""
from datetime import timedelta
from uuid import uuid4

from django.conf import settings as django_settings

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def upload(case, patch):
    from apps.makerspaces import public_page_assets as assets
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.models_page_cleanup import PublicPageObjectCleanup
    from apps.makerspaces.models_public_pages import MakerspacePublicPageAsset
    from tests.events.collab_helpers import make_staff
    from tests.public_pages.test_l1_assets import picture
    patch.setattr(django_settings, "INFRA_HOSTS", ["testserver", "localhost"], raising=False)
    patch.setattr(django_settings, "PUBLIC_APP_BASE_URL", "http://testserver", raising=False)
    objects = {}
    patch.setattr(assets.website_assets, "_put", lambda name, data, mime: objects.update({name: data}))
    patch.setattr(assets.website_assets, "delete_object", lambda name: objects.pop(name, None) is not False)
    patch.setattr(assets.limits, "add_storage", lambda owner, size: None)
    patch.setattr(assets.limits, "free_storage", lambda owner, size: None)
    space = Makerspace.objects.create(name="Page lab", slug="r32bpg-" + uuid4().hex[:10])
    staff = make_staff(space)
    freeze(patch, case.now)
    result = assets.upload("makerspace", space.pk, actor=staff, version=0, file=picture(), alt_text="Workbench")
    asset = MakerspacePublicPageAsset.objects.get(pk=result["asset"]["id"])
    job = PublicPageObjectCleanup.objects.get(object_key=asset.object_key)
    assert (job.owner_kind, job.owner_id, job.due_at, job.completed_at) == ("makerspace", space.pk, case.now + timedelta(hours=24), None), (case.name, job.due_at)


def return_due(case, patch):
    from apps.events.models import Event
    from apps.separability import equipment_context_bridge as bridge
    from tests.events.test_event_equipment_desk import _enable, _event, _link
    from tests.kit_helpers import kit_setup
    data = kit_setup("r32b-" + uuid4().hex[:8], product_kit=False)
    _enable(data.space)
    event = _event(data.space)
    _link(data.space, data.request, event)
    end = case.bounds[1]
    for hours in (0, 6):
        Event.objects.filter(pk=event.pk).update(starts_at=end - timedelta(hours=3), ends_at=end, equipment_return_hours=hours or None)
        due = end + timedelta(hours=hours)
        assert bridge.event_return_due(data.request, due - EDGE) == due, (case.name, hours)
        assert bridge.event_return_due(data.request, due) is None, (case.name, hours)


CASES = {key("makerspaces.public_page_assets", "upload"): upload,
         key("separability.equipment_context_bridge", "event_return_due"): return_due}
TRANSACTIONAL_CASES = set(CASES)
