"""QR and container API commands share the last slot with control add and restore."""
from copy import copy
from itertools import combinations_with_replacement

import pytest
from django.contrib import admin
from django.db import connection, transaction
from django.urls import reverse

from apps.boxes.models import Box, QrCode
from tests.inventory.qr_census_support_cx9_wp1r3c import operations, peer_client, world
from tests.limits_0120.admin_capacity_helpers_cx7 import bound_form, form_errors
from tests.makerspaces.test_daily_delivery_creator_races_cx7 import race
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.r2_superadmin_local.helpers import superadmin

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_qr_management, pytest.mark.area_scanner]
ALIASES = tuple(name for name, method in operations("qr") if name in {"qr-boxes", "qr-containers"})
CREATORS = (*ALIASES, "control_add", "control_restore", "containers", "container-detail", "container-move")


def test_creator_census_has_every_real_box_alias_and_registered_capacity_model():
    from apps.boxes.api_views_qr import CreateBoxQrView
    from django.urls import get_resolver
    from tests.modules.switch_matrix_helpers import _walk
    actual = {entry.name for _, entry in _walk(get_resolver().url_patterns)
              if getattr(entry.callback, "cls", None) is CreateBoxQrView}
    assert actual == set(ALIASES) == {"qr-boxes", "qr-containers"}
    assert admin.site._registry[Box].quota_key == "boxes"
    assert {field.name for field in Box._meta.fields} >= {"makerspace", "is_active"}


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("kinds", list(combinations_with_replacement(CREATORS, 2)))
def test_every_mixed_box_creator_pair_has_one_last_slot_winner_and_exact_refusal(native, kinds, settings):
    assert connection.vendor == "postgresql", "Mixed-creator proof requires production row locks"
    settings.MANAGED_PLANS_ENABLED = False
    space, _, client, _, _, _ = world(native)
    space.resource_limit_overrides = {"boxes": 1}
    space.save(update_fields=["resource_limit_overrides"])
    operator = superadmin("r3c-box-control")
    peer = peer_client(client)
    commands = []
    for index, kind in enumerate(kinds):
        if kind in {*ALIASES, "containers", "container-detail", "container-move"}:
            caller = [client, peer][index]
            if kind in ALIASES:
                url = reverse(kind)
                body = {"makerspace_id": space.pk, "label": f"Candidate {index}"}
                send, success = caller.post, 201
            elif kind == "containers":
                url = reverse(kind, args=[space.pk])
                body = {"label": f"Candidate {index}"}
                send, success = caller.post, 201
            else:
                inactive = Box.objects.create(makerspace=space, label=f"Candidate {index}", is_active=False)
                url, body = reverse(kind, args=[inactive.pk]), {"is_active": True}
                send, success = (caller.patch if kind == "container-detail" else caller.post), 200

            def api_call(send=send, url=url, body=body, success=success):
                response = send(url, body, format="json")
                if response.status_code == success:
                    assert response_pair(response) == (success, None)
                    return True, "created"
                assert response_pair(response) == (409, "boxes_quota_reached")
                return False, "boxes_quota_reached"
            commands.append(api_call)
            continue
        row = Box(makerspace=space, label=f"Candidate {index}", is_active=kind != "control_restore")
        if kind != "control_add":
            row.save()
        changed = copy(row)
        changed.is_active = True
        form, model_admin, request, _ = bound_form(changed, operator, instance=None if kind == "control_add" else row)
        def control_call(form=form, model_admin=model_admin, request=request, kind=kind):
            with transaction.atomic():
                assert (model_admin.has_add_permission(request) if kind == "control_add"
                        else model_admin.has_change_permission(request, form.instance)) is True
                if not form.is_valid():
                    assert [code for code, _ in form_errors(form)] == ["boxes_quota_reached"]
                    return False, "boxes_quota_reached"
                model_admin.save_model(request, form.save(commit=False), form, kind != "control_add")
            return True, "created"
        commands.append(control_call)
    assert sorted(race(lambda index: commands[index]())) == [(False, "boxes_quota_reached"), (True, "created")]
    assert Box.objects.filter(makerspace=space, is_active=True).count() == 1


def test_container_quota_counts_only_active_rows_and_refusals_leave_qr_and_stock_unchanged():
    space, _, client, _, _, _ = world(False)
    space.resource_limit_overrides = {"boxes": 1}
    space.save(update_fields=["resource_limit_overrides"])
    url = reverse("containers", args=[space.pk])
    active = client.post(url, {"label": "Last active"}, format="json")
    assert response_pair(active) == (201, None)
    inactive = client.post(url, {"label": "Inactive", "is_active": False}, format="json")
    assert response_pair(inactive) == (201, None)
    detail = reverse("container-detail", args=[inactive.data["id"]])
    renamed = client.patch(detail, {"label": "Inactive renamed"}, format="json")
    assert response_pair(renamed) == (200, None)
    assert (renamed.data["label"], renamed.data["is_active"]) == ("Inactive renamed", False)
    before_boxes = list(Box.objects.filter(makerspace=space).order_by("pk").values())
    before_qrs = list(QrCode.objects.filter(makerspace=space).order_by("pk").values())
    refused = client.post(url, {"label": "Over allowance"}, format="json")
    assert response_pair(refused) == (409, "boxes_quota_reached")
    refused = client.patch(detail, {"is_active": True}, format="json")
    assert response_pair(refused) == (409, "boxes_quota_reached")
    assert list(Box.objects.filter(makerspace=space).order_by("pk").values()) == before_boxes
    assert list(QrCode.objects.filter(makerspace=space).order_by("pk").values()) == before_qrs
    former = reverse("container-detail", args=[active.data["id"]])
    assert response_pair(client.patch(former, {"is_active": False}, format="json")) == (200, None)
    assert response_pair(client.patch(detail, {"is_active": True}, format="json")) == (200, None)
    assert list(Box.objects.filter(makerspace=space, is_active=True).values_list("pk", flat=True)) == [inactive.data["id"]]
