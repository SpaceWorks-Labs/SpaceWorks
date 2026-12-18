"""Shelf check retries preserve the recorded findings and their audit."""
import json
from hashlib import sha256

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.devices.models import ShelfCheck
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.inventory_census_D07 import answer
from tests.census.test_shop_census_D02 import observed
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import make_member, make_product

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_audit]
CASES = ("apps.devices.views_shelf.ShelfCheckListView:POST",)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_shelf_check_replays_the_findings_and_refuses_a_changed_note(transport):
    space = live_space("d02-shelf-check", MODULE_KEYS)
    actor = make_member("d02-shelf-check-manager", space)
    location = "Tool cage"
    product = make_product(space, storage_location=location)
    path = reverse("devices:admin-shelf-checks", args=[space.pk])
    entries = [{"location": location, "status": "attention", "note": "Replace the label"}]
    request = observed(prepare_replay(world_for(space, actor, product=product), path, transport=transport,
                                      values={"scope_label": "East shelves", "entries": entries}))
    different = request.changed({("entries", 0, "note"): "Tighten the shelf bracket"})
    assert different.headers == request.headers
    rows = ShelfCheck.objects.filter(makerspace=space, checked_by=actor)
    audits = AuditLog.objects.filter(makerspace=space, actor=actor, action="devices.shelf_check_saved")
    assert rows.count() == audits.count() == 0

    first = request.send()
    assert answer(first) == (201, None), first.data
    check = rows.get()
    identity = ["devices.shelf_check", actor.pk, request.headers["HTTP_IDEMPOTENCY_KEY"]]
    assert check.submission_key == sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()
    assert (check.scope_label, check.entries, check.ok_count, check.attention_count) == ("East shelves", entries, 0, 1)
    assert (first.data["id"], first.data["entries"], first.data["ok_count"], first.data["attention_count"]) == (
        str(check.pk), entries, 0, 1,
    )
    receipt = audits.get()
    assert receipt.meta == {"shelf_check_id": str(check.pk), "ok_count": 0, "attention_count": 1}

    before = request.effects()
    replay = request.send()
    assert answer(replay) == (201, None) and replay.data == first.data
    conflict = different.send()
    assert answer(conflict) == (409, "idempotency_key_reused"), conflict.data
    assert rows.get().pk == check.pk and audits.get().pk == receipt.pk
    unchanged(before)
