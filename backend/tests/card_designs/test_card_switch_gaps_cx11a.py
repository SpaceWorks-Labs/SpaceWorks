"""Card switch gaps use retained holders, published design inputs and actual device grants."""
import pytest
from django.apps import apps

from tests.modules.switch_gap_helpers_cx11a import http_cycle
from tests.modules.test_switch_matrix_objects_ev_support import disable
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["cards.photo_cutout", "events.badge_designer", "events.role_badges",
                                 "events.badge_desk_print", "membership.card_desk_print",
                                 "events.wallet_passes", "membership.wallet_passes"])
def test_card_switch_refuses_off_without_dml_and_restores_real_holder_surface(key, native):
    space, client, foreign, rows = world(native)
    kwargs, method, body = {"pk": rows["event"].pk}, "get", {}
    off = (404, "not_found")
    if key == "cards.photo_cutout":
        name, kwargs = "admin-staff-card-photo-cutout", {"pk": rows["staff_card"].pk}
    elif key == "events.badge_designer":
        name = "admin-event-badge-designs"
    elif key == "events.role_badges":
        name, method, kwargs = "admin-event-badge-design-role", "post", {**kwargs, "role": "mentor"}
    elif key == "events.badge_desk_print":
        apps.get_model("events", "EventIdCard").objects.create(event=rows["event"], makerspace=space,
            registration=rows["registration"], valid_until=rows["event"].ends_at)
        name, off = "admin-event-badge-desk", (404, "feature_disabled")
    elif key == "membership.card_desk_print":
        name, kwargs = "admin-staff-card-print-face", {"pk": rows["staff_card"].pk}
    else:
        alternative = "events.wallet_passes" if key.startswith("membership") else "membership.wallet_passes"
        disable(space, alternative)
        name, kwargs, off = "admin-wallet-credentials", {"makerspace_id": space.pk}, (404, "feature_disabled")
    # 494 preserves native device binding; 481/494 conceal scoped browser lookups.
    # 506 applies at the real browser event-ID staff surface, including badge reads.
    foreign_pair = (403, "permission_denied") if native else (404, "not_found")
    if not native and key.startswith("events.") and "wallet" not in key:
        from tests.accounts.superadmin_parity_helpers import bearer
        foreign = bearer(foreign.handler._force_user)
        foreign_pair = (403, "permission_denied")
    owner = "events" if key.startswith("events.") else "membership"
    # Wallet configuration has two independent admission alternatives. Keep the
    # other one disabled while proving either owning module alone.
    module_code = "module_disabled"
    if key == "events.wallet_passes":
        module_code = "feature_disabled"  # the disabled membership alternative supplies the refusal
    prerequisites = (("membership.staff_cards", (404, "feature_disabled")),) if key in {
        "cards.photo_cutout", "membership.card_desk_print"} else ()
    if key in {"events.badge_designer", "events.role_badges", "events.badge_desk_print"}:
        prerequisites += (("events.id_cards", (404, "feature_disabled")),)
    if key == "events.role_badges":
        prerequisites += (("events.badge_designer", (404, "not_found")),)
    http_cycle(space, client, key, name, kwargs, method=method, body=body, off=off,
        foreign=foreign, foreign_pair=foreign_pair,
        missing_kwargs={**kwargs, next(iter(kwargs)): 2147483647},
        missing_pair=(403, "permission_denied") if native else (404, "not_found"),
        extra_switches=((owner, (404, module_code)), *prerequisites))
