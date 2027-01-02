"""D11, real objects: the view's own permission rule refuses, and so does a space with its modules off."""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.data_export.models import DataExportJob
from apps.machines.models import ServiceQueue
from apps.makerspaces.models import GuestPass, GuestPassInvite, Makerspace, MembershipErasureRequest
from apps.operations.models import StocktakeLine, StocktakeSession
from tests.accounts.account_factories import make_membership, make_staff
from tests.admin_api.test_flow_staff_cards_1_0_0 import _staff_world
from tests.fork_parity.test_fx_h_machine_money import PUBLIC_QUEUE_NAME, _machine_manager, _queue_url, world
from tests.l3_local.helpers import card_space, client as card_client, manager as card_manager
from tests.makerspaces.test_guest_staff_invites_2292 import World
from tests.operations.test_stocktake_cancel_fx_lending import _count, _open_session
from tests.parity_0120.o_b4.test_verify_staff_print_jobs import _card_with_token
from tests.return_helpers import authenticated_client, make_product, make_space, make_user

pytestmark = pytest.mark.django_db
REASON = "Request received by e-mail"


def _case(space, client, url, body=None, *, method="post", unchanged):
    send = lambda api: getattr(api, method)(url, body or {}, format="json")  # noqa: E731
    return SimpleNamespace(space=space, client=client, send=send, unchanged=unchanged)


def _guest_invitation():
    scene = World()
    scene.issue(scene.elsewhere.email)
    invite = GuestPassInvite.objects.get()
    return _case(scene.space, scene.manager, scene.url("admin-guest-invitation-withdraw", invite.pk),
                 unchanged=lambda: GuestPassInvite.objects.get(pk=invite.pk).withdrawn_at is None)


def _member_space(feature):
    space = make_space("d11-rules")
    Makerspace.objects.filter(pk=space.pk).update(
        enabled_modules=["membership", "member_accounts"], enabled_features=[feature])
    person = make_user("d11-rules-member", access_status="active")
    make_membership(person, space)
    manager = make_staff(space, username="d11-rules-manager", access_status="active")
    return space, person, authenticated_client(manager)


def _data_export():
    space, person, client = _member_space("membership.self_export")
    return _case(space, client, reverse("admin-member-data-export", args=[space.pk, person.pk]), {"reason": REASON},
                 unchanged=lambda: not DataExportJob.objects.exists())


def _erasure():
    space, person, client = _member_space("membership.erasure")
    return _case(space, client, reverse("admin-member-erasure-record", args=[space.pk, person.pk]), {"reason": REASON},
                 unchanged=lambda: not MembershipErasureRequest.objects.exists())


def _member_card():
    space = card_space("d11-face", features=("membership.card_desk_print",))
    manager = card_manager(space)
    card, _token = _card_with_token(space, manager)

    def unchanged():
        card.refresh_from_db()
        return card.print_count == 0

    return _case(space, card_client(manager), reverse("admin-member-card-print-face", args=[card.pk]),
                 {"operation_id": str(uuid4()), "card_ids": [card.pk]}, unchanged=unchanged)


def _staff_card():
    space, client, _foreign, (first, *_rest) = _staff_world()
    space.enabled_features = [*space.enabled_features, "membership.card_desk_print"]
    space.save(update_fields=["enabled_features"])
    card_id = client.post(reverse("admin-staff-cards", args=[space.pk]), {"membership_id": first.pk},
                          format="json").data["id"]
    from apps.card_designs.models import StaffCard

    return _case(space, client, reverse("admin-staff-card-print-face", args=[card_id]),
                 {"operation_id": str(uuid4()), "card_ids": [card_id]},
                 unchanged=lambda: StaffCard.objects.get(pk=card_id).print_count == 0)


def _stocktake_cancel():
    space, client, session_id = _open_session("d11-cancel")
    return _case(space, client, reverse("stocktake-cancel", args=[session_id]),
                 unchanged=lambda: StocktakeSession.objects.get(pk=session_id).status != "cancelled")


def _stocktake_line():
    space, client, session_id = _open_session("d11-line")
    line_id = _count(client, session_id, make_product(space, "Saw"))
    return _case(space, client, reverse("stocktake-count-line-delete", args=[session_id, line_id]), method="delete",
                 unchanged=lambda: StocktakeLine.objects.filter(pk=line_id).exists())


def _printer_queue():
    scene = world("d11-queue", printing=True, machines=0)
    return _case(scene.space, _machine_manager(scene, type_scope=True), _queue_url(scene),
                 unchanged=lambda: not ServiceQueue.objects.filter(makerspace=scene.space, name=PUBLIC_QUEUE_NAME).exists())


CASES = [_guest_invitation, _data_export, _erasure, _member_card, _staff_card, _stocktake_cancel, _stocktake_line,
         _printer_queue]


@pytest.mark.parametrize("build", CASES)
def test_staff_without_the_right_are_refused_the_real_object(build):
    cache.clear()
    case = build()
    lacking = make_staff(case.space, username="d11-lacking", role_slug="event_manager", access_status="active")
    answer = case.send(authenticated_client(lacking))
    assert answer.status_code in (403, 404), (answer.status_code, getattr(answer, "data", None))
    assert case.unchanged()


@pytest.mark.parametrize("build", CASES)
def test_the_entitled_person_is_refused_once_the_modules_are_off(build):
    cache.clear()
    case = build()
    Makerspace.objects.filter(pk=case.space.pk).update(enabled_modules=[], enabled_features=[])
    answer = case.send(case.client)
    assert answer.status_code in (403, 404, 409), (answer.status_code, getattr(answer, "data", None))
    assert case.unchanged()


@pytest.mark.parametrize("name, body", [
    ("member-guest-invitation-accept", {}),
    ("member-sponsored-invite-withdraw", {"email": "nobody@example.test"}),
])
def test_guest_pass_member_writes_are_refused_once_the_modules_are_off(name, body):
    cache.clear()
    scene = World()
    scene.issue(scene.elsewhere.email)
    invite = GuestPassInvite.objects.get()
    Makerspace.objects.filter(pk=scene.space.pk).update(enabled_modules=[], enabled_features=[])
    args = [scene.space.pk, *([invite.pk] if name.endswith("accept") else [])]
    answer = authenticated_client(scene.elsewhere).post(reverse(name, args=args), body, format="json")
    assert answer.status_code in (403, 404, 409), (answer.status_code, getattr(answer, "data", None))
    assert GuestPassInvite.objects.get(pk=invite.pk).withdrawn_at is None
    assert not GuestPass.objects.filter(makerspace=scene.space).exists()
