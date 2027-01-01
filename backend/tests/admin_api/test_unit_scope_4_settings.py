"""unit-scope-wider-4 F5, F6, F7 (decision 2301): settings, forms, templates and prices of every unit are whole-space work.

The cases marked `django_db` need PostgreSQL; the others do not.
"""
from unittest.mock import create_autospec
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse
from rest_framework.generics import GenericAPIView

from apps.accounts import rbac
from tests.admin_api.unit_scope_3_support import A, ACTOR, SPACE, forbids, limits, refused, three  # noqa: F401

REQUEST = NS(user=ACTOR, data={}, method="PATCH", query_params={}, headers={})
ROW = NS(pk=5, makerspace_id=SPACE.pk)


def test_evidence_retention_is_changed_by_whole_space_staff_only(limits, monkeypatch):
    from apps.evidence import views_retention as views
    monkeypatch.setattr(views, "_manageable_makerspace", lambda *args: SPACE)
    saved = []
    monkeypatch.setattr(views, "update_policy", lambda *args: saved.append(args) or {})
    monkeypatch.setattr(views, "EvidenceRetentionPolicySerializer", lambda payload: NS(data=payload))
    request = NS(user=ACTOR, data={"object_retention_days": 90})
    limits.narrow = {A.MANAGE_MAKERSPACE}
    assert refused(views.EvidenceRetentionPolicyView().patch, request, 7) and not saved
    limits.narrow = set()
    assert views.EvidenceRetentionPolicyView().patch(request, 7).status_code == 200 and saved


def test_the_mail_server_test_is_whole_space_work(limits):
    from apps.admin_api.views_space_email_test import MakerspaceEmailTestView
    limits.narrow = {A.MANAGE_MAKERSPACE}
    assert refused(MakerspaceEmailTestView().post, REQUEST, 7)


def test_an_api_client_is_changed_by_whole_space_staff_only(limits, monkeypatch):
    from apps.admin_api.api_client_views import ApiClientDetailView
    client = NS(makerspace_id=7)
    monkeypatch.setattr(GenericAPIView, "get_object", lambda self: client)
    limits.narrow = {A.MANAGE_MAKERSPACE}
    view = ApiClientDetailView()
    for method in ("PATCH", "DELETE"):
        view.request = NS(user=ACTOR, method=method)
        assert refused(view.get_object)
    view.request = NS(user=ACTOR, method="GET")
    assert view.get_object() is client  # reading stays open
    client.makerspace_id, view.request.method = None, "DELETE"
    assert view.get_object() is client  # a platform client belongs to no space


def test_job_forms_and_materials_are_whole_space_work(limits, monkeypatch):
    from apps.machines import views_materials as views
    monkeypatch.setattr(views, "managed_space", lambda *args: SPACE)
    limits.narrow = {A.MANAGE_MAKERSPACE}
    assert refused(views.whole_space, ACTOR, 7)
    for view, call in ((views.MaterialListView, "post"), (views.MaterialDetailView, "patch"),
                       (views.MaterialDetailView, "delete")):
        assert refused(getattr(view(), call), REQUEST, makerspace_id=7, pk=1)
    limits.narrow = set()
    assert views.whole_space(ACTOR, 7) is SPACE


def test_machine_type_templates_are_whole_space_work(limits, monkeypatch):
    from apps.machines import template_apply, views_consumable_profiles as views
    monkeypatch.setattr(rbac, "is_space_manager_identity", lambda *args: True)
    monkeypatch.setattr(views, "get_object_or_404", lambda *args, **kwargs: SPACE)
    monkeypatch.setattr(views, "require_module", lambda *args: None)
    limits.narrow = {A.MANAGE_MAKERSPACE}
    assert views._manager_space(ACTOR, 7) is SPACE  # the catalogue stays readable
    assert refused(views._manager_space, ACTOR, 7, write=True)
    assert refused(template_apply._new_type, ACTOR, SPACE, {"name": "Laser", "spec": {}}, "", "")


def test_type_set_up_is_whole_space_work(limits, monkeypatch):
    from apps.machines import views_type_setup as views
    monkeypatch.setattr(views, "space_and_type", lambda *args, **kwargs: (SPACE, NS(pk=1)))
    limits.narrow = {A.MANAGE_MACHINES}
    assert refused(views.TypeSetupView().patch, REQUEST, 7, 1)
    assert refused(views.TypeBookingDefaultsApplyView().post, REQUEST, 7, 1)


def test_a_types_documents_are_whole_space_work(limits, monkeypatch):
    """unit-scope-wider-4b L2: every unit reads them. Nothing is signed, stored or looked up for a limited role."""
    from apps.machines import views_type_setup as views
    monkeypatch.setattr(views, "space_and_type", lambda *args, **kwargs: (SPACE, NS(pk=1)))
    done = []
    monkeypatch.setattr(views, "get_object_or_404", lambda *args, **kwargs: NS(pk=3))
    monkeypatch.setattr(views.type_documents, "remove", lambda *args: done.append("removed"))
    monkeypatch.setattr(views.type_documents, "presign", lambda *args, **kwargs: done.append("signed") or ("key", {}))
    monkeypatch.setattr(views.type_documents, "attach", lambda *args, **kwargs: done.append("attached"))
    monkeypatch.setattr(views.type_documents, "signed_url", lambda row: "https://files.example/x")
    file = {"filename": "manual.pdf", "content_type": "application/pdf"}
    limits.narrow = {A.MANAGE_MACHINES}
    assert refused(views.TypeDocumentPresignView().post, NS(user=ACTOR, data=file), 7, 1)
    assert refused(views.TypeDocumentsView().post, NS(user=ACTOR, data={"object_key": "k", "original_filename": "m.pdf"}), 7, 1)
    assert refused(views.TypeDocumentDetailView().delete, REQUEST, 7, 1, 3) and not done
    assert views.TypeDocumentDetailView().get(REQUEST, 7, 1, 3).status_code == 200  # reading stays open
    limits.narrow = set()
    assert views.TypeDocumentPresignView().post(NS(user=ACTOR, data=file), 7, 1).status_code == 201
    assert views.TypeDocumentDetailView().delete(REQUEST, 7, 1, 3).status_code == 204 and done == ["signed", "removed"]


def test_a_material_price_is_whole_space_work(limits, monkeypatch):
    from apps.machines import consumable_profile_services as profiles
    monkeypatch.setattr(profiles, "require_module_locked", lambda *args: SPACE)
    monkeypatch.setattr(profiles, "_check", lambda *args: None)
    limits.narrow = {A.MANAGE_MACHINES}
    assert refused(profiles.create.__wrapped__, ACTOR, SPACE, NS(pk=1), {"key": "pla"})
    assert refused(profiles.update.__wrapped__, ACTOR, ROW, {"unit_price": "0"})
    assert refused(profiles.remove.__wrapped__, ACTOR, ROW)


def test_a_room_with_a_price_is_opened_by_whole_space_staff_only(limits, monkeypatch):
    from apps.bookings import booking_authority, services_spaces
    monkeypatch.setattr(services_spaces, "lock_makerspace", create_autospec(services_spaces.lock_makerspace, side_effect=lambda *args, **kwargs: SPACE))
    monkeypatch.setattr(booking_authority, "require_tenant", lambda *args: None)
    limits.narrow = {A.MANAGE_BOOKINGS}
    room = dict(makerspace=SPACE, actor=ACTOR, name="Room", kind="meeting", description="", capacity=1, location="",
                is_public=False, audit_service=None)
    assert refused(services_spaces.create_space.__wrapped__, payment_amount=5, **room)


def test_the_price_card_of_a_room_is_read_only_for_a_limited_manager(limits, monkeypatch):
    from apps.bookings import booking_authority
    from apps.payments.pricing import admin_services, targets
    room, kind = NS(pk=4, makerspace_id=7), targets.T.BOOKABLE_SPACE
    monkeypatch.setattr(booking_authority, "can_manage_grants", lambda *args: True)
    monkeypatch.setattr(admin_services, "_lock_space", lambda space: space)
    monkeypatch.setattr(admin_services, "_target", lambda *args: room)
    limits.narrow = {targets.ACTIONS[kind]}
    assert targets.can_view(ACTOR, kind, room) and not targets.can_price(ACTOR, kind, room)
    assert refused(admin_services.set_override.__wrapped__, ACTOR, SPACE, kind, 4, "per_booking", mode="free")
    limits.narrow = set()
    assert targets.can_price(ACTOR, kind, room)


@pytest.mark.django_db(transaction=True)
def test_a_limited_manager_keeps_room_work_but_not_its_price():
    from apps.bookings.models import BookableSpace
    world, lead, boss, unlimit = three("usw4-room", modules=("bookings",))
    room = BookableSpace.objects.create(makerspace=world.space, name="Room", kind="meeting", payment_amount="4.00",
                                        created_by=world.boss)
    url = reverse("admin-bookable-space-detail", kwargs={"pk": room.pk})
    assert lead.patch(url, {"description": "By the door", "payment_amount": "4.000"}, format="json").status_code == 200
    assert forbids(lead.patch(url, {"payment_amount": "0"}, format="json"))
    room.refresh_from_db()
    assert room.description == "By the door" and room.payment_amount == 4
    unlimit()
    assert lead.patch(url, {"payment_amount": "3"}, format="json").status_code == 200
    assert boss.patch(url, {"payment_amount": "2"}, format="json").status_code == 200


@pytest.mark.django_db(transaction=True)
def test_a_limited_manager_changes_no_material_price():
    from apps.machines.models import MachineType
    from apps.machines.models_consumable_profiles import MachineTypeConsumable
    world, lead, boss, _unlimit = three("usw4-price", modules=("machines",))
    kind = MachineType.objects.create(makerspace=world.space, name="Laser", slug="laser")
    row = MachineTypeConsumable.objects.create(makerspace=world.space, machine_type=kind, key="ply", name="Ply",
                                               kind="material", unit="g", unit_price="2.00", record_by=["staff"])
    url = world.url("machine-type-consumable-detail", type_id=kind.pk, pk=row.pk)
    assert forbids(lead.patch(url, {"unit_price": "0"}, format="json")) and forbids(lead.delete(url))
    row.refresh_from_db()
    assert row.unit_price == 2
    assert boss.patch(url, {"unit_price": "3"}, format="json").status_code == 200


@pytest.mark.django_db(transaction=True)
def test_a_limited_manager_rotates_no_api_secret():
    from apps.apiclients.models import ApiClient
    from tests.bookings.staff_grant_helpers import client_for
    world, _lead, _boss, _unlimit = three("usw4-key")
    # A scope a space may grant itself: rotating a client with any other scope is the superadmin's alone.
    client, secret = ApiClient.issue(label="Site", makerspace=world.space, scopes=["public:read"],
                                     client_type="server", created_by=world.boss,
                                     allowed_origins=["https://site.example.test"])
    rotate = reverse("admin-api-client-rotate-secret", kwargs={"pk": client.pk})
    assert forbids(client_for(world.lead).post(rotate))
    client.refresh_from_db()
    assert client.get_secret() == secret
    assert client_for(world.boss).post(rotate).status_code == 200
