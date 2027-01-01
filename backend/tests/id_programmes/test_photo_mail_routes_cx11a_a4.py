"""A4 programme photos and explicit email: real metadata/audit, external bytes only faked."""
import pytest
from django.apps import apps

from apps.card_designs import photos
from apps.id_programmes import cards
from tests.events.test_lane_e_artwork import png
from tests.events.route_support_cx11a_a4 import audit, exact, off_restore, send
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "membership.id_programmes"])
def test_programme_photo_presign_finalize_and_request_keep_photo_and_consent(native, key, monkeypatch):
    space, client, foreign, rows = world(native)
    card = rows["programme_card"]
    final = {}
    monkeypatch.setattr(photos, "presign_staging", lambda k, t, cap: {"url": "https://storage.example/staging/" + k, "method": "PUT"})
    monkeypatch.setattr(photos, "take_staging", lambda k, cap: png())
    # The photo is written before the lock, by `stored_photo.store_new_photo`, which reads storage.
    monkeypatch.setattr("apps.card_designs.storage.put_bytes", lambda k, data, kind: final.update({k: data}))
    kwargs = {"pk": card.pk}
    presign_body = {"content_type": "image/png"}
    presign = exact(send(client, "admin-id-programme-card-photo", kwargs, presign_body), 201)
    assert presign["url"].endswith("staging/" + presign["object_key"])
    body = {"object_key": presign["object_key"], "holder_consented": True}
    assert exact(send(client, "admin-id-programme-card-photo", kwargs, body, "put")) == {"photo_set": True}
    card.refresh_from_db()
    retained_key = card.photo_object_key
    assert retained_key == presign["object_key"] and retained_key in final
    assert card.photo_consent_at is not None and card.photo_content_type == "image/png"
    audit(space, "id_programme.card_photo_updated", card)
    audit(space, "card.photo_set_by_staff", card)
    requested = exact(send(client, "admin-id-programme-card-photo-request", kwargs, {"reason": "Please update"}), 201)
    request = apps.get_model("card_designs", "CardPhotoRequest").objects.get(pk=requested["id"])
    assert (request.programme_card_id, request.reason, request.resolved_at) == (card.pk, "Please update", None)
    audit(space, "card.photo_requested", card)
    calls = [("admin-id-programme-card-photo", presign_body, "post"),
             ("admin-id-programme-card-photo", body, "put"),
             ("admin-id-programme-card-photo-request", {"reason": "Please update"}, "post")]
    def outsider():
        # 481/494/524: programme card standing is scoped; native tenant binding stays intact.
        for name, data, method in calls:
            with no_domain_writes():
                exact(send(foreign, name, kwargs, data, method), 403 if native else 404,
                      "permission_denied" if native else "not_found")
    def restored():
        card.refresh_from_db()
        assert card.photo_object_key == retained_key and card.photo_consent_at is not None
        replacement = exact(send(client, calls[0][0], kwargs, presign_body), 201)
        assert replacement["object_key"] != retained_key
        exact(send(client, calls[1][0], kwargs, body, "put"))
        request.refresh_from_db()
        assert request.resolved_at is None
        exact(send(client, calls[1][0], kwargs, {**body, "object_key": replacement["object_key"]}, "put"))
        request.refresh_from_db()
        assert request.resolved_at is not None
        exact(send(client, calls[2][0], kwargs, {"reason": "New request"}), 201)
    off_restore(space, key, [lambda fresh, n=n, b=b, m=m: send(client, n, kwargs, b, m)
        for n, b, m in calls], outsider=outsider, restored=restored)


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "membership.id_programmes", "email"])
def test_explicit_programme_email_stamps_card_once_and_refuses_off_without_sending(native, key):
    space, client, foreign, rows = world(native)
    card = rows["programme_card"]
    cards.decide(rows["role"].member, rows["programme"], "approve", [card.pk])
    kwargs, name = {"pk": card.pk}, "admin-id-programme-card-email"
    assert exact(send(client, name, kwargs), 202) == {"queued": True}
    card.refresh_from_db()
    assert card.last_emailed_at is not None
    audit(space, "id_programme.card_emailed", card)
    # Clear only the cooldown in the restored savepoint, so restoration proves
    # an actual new send admission, not a cooldown refusal.
    def restored():
        type(card).objects.filter(pk=card.pk).update(last_emailed_at=None)
        assert exact(send(client, name, kwargs), 202) == {"queued": True}
        audit(space, "id_programme.card_emailed", card, count=2)
    def outsider():
        with no_domain_writes():
            exact(send(foreign, name, kwargs), 403 if native else 404,
                  "permission_denied" if native else "not_found")  # 494/524
    off_restore(space, key, [lambda fresh: send(client, name, kwargs)],
        off=(400, "invalid") if key == "email" else (404, "not_found"), outsider=outsider, restored=restored)
