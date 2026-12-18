"""RECOVER-MEMBER (decision 1217): the card-template save and the event badge role route, in their live and closed states.

The route is named through `send`, which resolves it with `reverse`. Role families and tenancy use the shared
`assert_role_families` probe (exact status and code, foreign id byte-identical to a missing id, nothing written).
"""
import pytest
from django.utils import timezone

from apps.card_designs.models import CardDesign, CardTemplate
from tests.card_designs.flow_cd_world import FEATURES, ABSENT, assert_role_families, audit_count, build, override, pair, send

pytestmark = pytest.mark.django_db
BADGE_FEATURES = (*FEATURES, "events.badge_designer", "events.role_badges")


def _save_body(design, name):
    return {"design_id": design.pk, "name": name, "description": "d"}


def test_saving_a_design_as_a_template_by_caller_family_and_foreign_space():
    w = build("rm-tpl-roles")
    design = override(w)
    kwargs = {"makerspace_id": w.space.pk}
    assert_role_families(w, "admin-card-templates", kwargs, body=_save_body(design, "Refused"),
                         absent_key="makerspace_id")
    assert not CardTemplate.objects.filter(makerspace=w.space).exists()
    assert pair(send(w.sm, "admin-card-templates", kwargs, _save_body(design, "Saved"))) == (201, None)  # home control
    assert CardTemplate.objects.filter(makerspace=w.space, name="Saved").count() == 1


def test_an_archived_design_can_still_be_saved_and_a_foreign_or_missing_design_is_the_same_404():
    w = build("rm-tpl-closed")
    design = override(w)
    CardDesign.objects.filter(pk=design.pk).update(archived_at=timezone.now())
    kwargs = {"makerspace_id": w.space.pk}
    assert pair(send(w.sm, "admin-card-templates", kwargs, _save_body(design, "From archived"))) == (201, None)
    foreign_design = override(build("rm-tpl-foreign"))
    before = audit_count()
    theirs = send(w.sm, "admin-card-templates", kwargs, _save_body(foreign_design, "Theirs"))
    gone = send(w.sm, "admin-card-templates", kwargs, {"design_id": ABSENT, "name": "Gone", "description": "d"})
    assert pair(theirs) == pair(gone) == (404, "not_found") and theirs.json() == gone.json()
    assert audit_count() == before
    assert CardTemplate.objects.filter(makerspace=w.space).count() == 1


def test_badge_design_role_route_live_creates_once_and_closed_is_the_404_that_writes_nothing():
    from tests.l3_local.helpers import card_event

    w = build("rm-badge-role", features=BADGE_FEATURES)
    event = card_event(w.space)
    live = {"pk": event.pk, "role": "crew"}
    attendee = send(w.sm, "admin-event-badge-design-role", {"pk": event.pk, "role": "attendee"})
    assert pair(attendee) == (200, None) and attendee.json()["created"] is True
    first = send(w.sm, "admin-event-badge-design-role", live)
    assert pair(first) == (200, None) and first.json()["created"] is True
    again = send(w.sm, "admin-event-badge-design-role", live)
    assert pair(again) == (200, None) and again.json()["created"] is False
    assert again.json()["design"]["id"] == first.json()["design"]["id"]
    # closed: an unknown role, then the role-badges switch off
    before, designs = audit_count(), CardDesign.objects.count()
    assert pair(send(w.sm, "admin-event-badge-design-role", {"pk": event.pk, "role": "wizard"})) == (404, "not_found")
    w.space.enabled_features = [f for f in w.space.enabled_features if f != "events.role_badges"]
    w.space.save(update_fields=["enabled_features", "updated_at"])
    assert pair(send(w.sm, "admin-event-badge-design-role", {"pk": event.pk, "role": "mentor"})) == (404, "not_found")
    assert pair(send(w.sm, "admin-event-badge-design-role", {"pk": event.pk, "role": "attendee"})) == (200, None)
    assert audit_count() == before and CardDesign.objects.count() == designs
