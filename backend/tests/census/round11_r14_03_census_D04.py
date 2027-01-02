"""Round 14 shard 03 (decisions 760, 898): card-photo background work - the heavy card world (a live member card holder in a space with the switches on).

The worker side (the cut-out dispatcher, the reminder sender) is a recorder, so the oracle is WHICH row the claim query hands over. Windows are ELAPSED durations (decision 898):

* ``card_designs.cutouts.resume_stuck``    a queued cut-out nobody works is re-dispatched once ``updated_at <= now - 15 min`` (inclusive)
* ``card_designs.photos.send_due_reminders``  an open photo request is reminded once ``created_at <= now - 7 d`` (inclusive)
"""
from datetime import timedelta
from unittest import mock
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r14_world_census_D04 import at
from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.scenarios_census_D04 import key


def _switch_on(tenant, *features):
    space = tenant.space
    space.enabled_modules = sorted(set(space.enabled_modules) | {"membership"})
    space.enabled_features = sorted(set(space.enabled_features) | set(features))
    space.save(update_fields=["enabled_modules", "enabled_features"])


def _member_card(tenant):
    from apps.makerspaces.models import Makerspace, MemberCard
    return fill(MemberCard, {Makerspace: tenant.space}, makerspace=tenant.space, card_number=uuid4().int % 2_000_000_000 + 1)


def _held(model_path, field, *features, **extra):
    module, _, name = model_path.rpartition(".")

    def build(tenant, value):
        from importlib import import_module
        model = getattr(import_module(module), name)
        _switch_on(tenant, *features)
        with at(value):
            return fill(model, tenant.ctx, makerspace=tenant.space, member_card=_member_card(tenant), **{field: value}, **extra)
    return build


def _recorded(target):
    def call(invoke, tenant, instant, row):
        seen = []

        def worker(pk, *args, **kwargs):
            seen.append(pk)
        with mock.patch(target, side_effect=worker):
            invoke()
        return [pk for pk in seen if pk == row.pk]
    return call


_CUTOUT = _held("apps.card_designs.models_cutout.CardPhotoCutout", "updated_at", "cards.photo_cutout", state="queued", source_key="census/source")
_REQUEST = _held("apps.card_designs.models_holders.CardPhotoRequest", "created_at")
_C, _P = "card_designs.cutouts", "card_designs.photos"
CASES = {
    key(_C, "resume_stuck"): liveness(key(_C, "resume_stuck"), ((_CUTOUT, "due_lte", timedelta(seconds=15 * 60)),),
                                      _recorded("apps.card_designs.tasks.dispatch_cutout"), scoped=False, per_probe=True),
    key(_P, "send_due_reminders"): liveness(key(_P, "send_due_reminders"), ((_REQUEST, "due_lte", timedelta(days=7)),),
                                            _recorded("apps.card_designs.notifications.photo_requested"), scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES)
