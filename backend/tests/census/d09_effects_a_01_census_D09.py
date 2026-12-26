"""D09 lane A, shard 01: staff service mounts (apps a-l) for the day-pass archive and the guest-pass desk waiver.

Each declaration names the exact table set and audit the valid body changes; generated_service_census_D09 re-derives
the claims from live source and generated_service_http_census_D09 proves them from execution (decision 922).
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.generated_service_effects_census_D09 import Effect, register
from tests.census.generated_service_setup_census_D09 import active_waiver, enable_features

DENY = {"browser": (404, "not_found"), "native": (403, "permission_denied")}
PRODUCT = "makerspaces.DayPassProduct"
PASS = "makerspaces.GuestPass"
SPACE = {"makerspace": "space"}


def _product(space, name="Census day pass"):
    from apps.makerspaces.models import DayPassProduct

    return DayPassProduct.objects.create(makerspace=space, name=name, amount=0, entitlements={})


def product_ready(world):
    enable_features(world, "membership.day_passes")
    return {"product_id": _product(world.space).pk}


def product_foreign(world):
    return {"product_id": _product(world.other_space).pk}


def _person(tag):
    from apps.accounts.models import User

    suffix = uuid4().hex[:10]
    return User.objects.create_user(username=f"d09-{tag}-{suffix}", email=f"d09-{tag}-{suffix}@example.test", password="password")


def _guest_pass(space, holder):
    from django.utils import timezone

    from apps.makerspaces.models import GuestPass

    now = timezone.now()
    return GuestPass.objects.create(
        makerspace=space, holder=holder, kind="day", status="issued", valid_from=now, valid_until=now + timedelta(hours=8),
        pass_date=now.date(), entitlements={"presence": True})


def pass_ready(world):
    enable_features(world, "membership.guest_passes")
    active_waiver(world)
    return {"pass_id": _guest_pass(world.space, _person("holder")).pk}


def pass_foreign(world):
    return {"pass_id": _guest_pass(world.other_space, _person("holder")).pk}


register("apps.admin_api.views_guest_pass_settings.DayPassProductArchiveView", "POST", Effect(
    audit=("membership.day_pass_product_archived",), tables=(PRODUCT,), rows={PRODUCT: {}}, scope={PRODUCT: SPACE},
    after={PRODUCT: {"archived_at": "set", "is_active": False}}, sources=("apps.makerspaces.guest_pass_day.archive_product",),
    actions=("manage_makerspace",), gates=("membership", "membership.day_passes"), bodyless=True, object_keys=("product_id",),
    foreign=product_foreign, setup=product_ready, outsider=DENY,
))

register("apps.admin_api.views_guest_passes.GuestPassDeskWaiverView", "POST", Effect(
    graph_bound=384,
    audit=("membership.guest_pass_waiver_stamped",), tables=(PASS,), rows={PASS: {}}, scope={PASS: SPACE},
    after={PASS: {"waiver_version": "census-v1", "waiver_accepted_at": "set"}},
    sources=("apps.makerspaces.guest_pass_lifecycle.stamp_waiver", "apps.makerspaces.membership_features.membership_feature_on"),
    actions=("manage_members",), gates=("membership", "membership.guest_passes"), bodyless=True, object_keys=("pass_id",),
    foreign=pass_foreign, setup=pass_ready, outsider=DENY,
))
