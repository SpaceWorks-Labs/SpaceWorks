"""Live member cards and credential-free walk-ins for the D07 controls."""
from contextlib import contextmanager
from io import BytesIO
from unittest.mock import Mock, patch


PHOTO = ("admin-member-card-photo-review", "POST")
PRESENCE = ("admin-member-card-presence", "POST")
RESOLVE = ("admin-member-card-resolve", "POST")
LIST = ("admin-member-cards", "GET")
SHEET = ("admin-member-cards-sheet", "POST")
CLAIMS = "admin-member-claim-code-list-create"
CASES = {PHOTO, PRESENCE, RESOLVE, LIST, SHEET, (CLAIMS, "GET"), (CLAIMS, "POST")}


@contextmanager
def photo_bucket():
    # 1290 sweep: keep staging, pinned validation and promotion real with a local private SDK; backend/apps/evidence/storage.py:140-172,181-218 and backend/apps/makerspaces/member_card_storage.py:45-83
    from apps.evidence import storage

    objects = {}

    def sign(_client, *, backend_client, bucket, key, content_type, max_bytes, ttl, requested, exact_bytes):
        assert backend_client is client and bucket and key.startswith("staging/member-cards/")
        assert content_type == "image/png" and 0 < exact_bytes <= max_bytes
        return {"method": "PUT", "url": f"https://storage.example.test/{key}"}

    def head(*, Bucket, Key):
        return {"ContentLength": len(objects[Key]), "VersionId": "d07-member-photo"}

    def get(*, Bucket, Key, VersionId=None):
        assert VersionId in (None, "d07-member-photo")
        return {"Body": BytesIO(objects[Key])}

    def put(*, Bucket, Key, Body, ContentType):
        assert Key.startswith("member-cards/") and ContentType == "image/png"
        objects[Key] = Body

    def delete(_client, *, bucket, key):
        objects.pop(key)

    client = Mock(head_object=head, get_object=get, put_object=put)
    with patch.object(storage, "_client", return_value=client), patch.object(storage, "_public_client", return_value=client), \
            patch.object(storage, "presign_upload", side_effect=sign), patch.object(storage, "delete_all_versions", side_effect=delete),             patch("apps.card_designs.storage._client", return_value=client):  # 1273 lane 5: the staged bytes are read and the photo written through card_designs.storage, which the module-wide empty-bucket double would otherwise answer
        yield objects


def pending_photo(card):
    # 1290 sweep: the holder submits a consented original while photo review is enabled; backend/apps/makerspaces/member_card_photo_review.py:32-66 and member_card_photo_review_views.py:74-79
    from apps.evidence.storage import staging_key
    from apps.makerspaces.member_card_storage import finalize_photo, presign_photo
    from tests.census.adapters.d07_state_builders import png_bytes

    data = png_bytes()
    with photo_bucket() as objects:
        upload = presign_photo(card, "image/png", size=len(data))
        key = upload["object_key"]
        objects[staging_key(key)] = data
        pending = finalize_photo(card.membership.user, card, object_key=key, content_type="image/png", consent=True)
        assert pending.photo_review_state == "pending" and key in objects
    return pending


def claim_command(case, world):
    # 1290 sweep: issue only to an active walk-in membership without login credentials and seed the active-code listing; backend/apps/makerspaces/walk_in_services.py:29-72 and backend/apps/accounts/services_claim.py:62-135,138-154
    from apps.accounts.services_claim import issue_claim_code
    from apps.makerspaces.guest_pass_policy import update_policy
    from apps.makerspaces.walk_in_services import create_walk_in_member

    update_policy(world.actor, world.space, {"walk_in_registration_creates": "membership"})
    member = create_walk_in_member(world.actor, world.space, display_name="D07 desk walk-in")
    if case[1] == "POST":
        return {}, {"membership_id": member.pk}, member.pk
    claim = issue_claim_code(actor=world.actor, makerspace_id=world.space.pk, membership_id=member.pk).claim
    return {}, None, claim.pk


def command(case, world):
    if case[0] == CLAIMS:
        return claim_command(case, world)

    # 1290 sweep: address an issued card with its actual desk QR or sheet selection; backend/apps/makerspaces/member_card_services.py:70-108,250-284 and member_card_admin_views.py:167-191
    from apps.makerspaces.member_card_services import active_qr
    from tests.census.adapters.d07_sweep_batch04_cards import new_card

    card = new_card(world)
    if case == PHOTO:
        return {"pk": card.pk}, {"decision": "approve"}, pending_photo(card)
    if case in {RESOLVE, PRESENCE}:
        body = {"payload": active_qr(card).payload}
        if case == PRESENCE:
            from apps.presence.policy import presets

            body["duration_minutes"] = presets(world.space)[0]
        return {}, body, card
    if case == SHEET:
        # 1290 sweep: one addressed card yields one page per enabled face; backend/apps/makerspaces/member_card_admin_views.py:173-192 and backend/apps/card_designs/sheets.py:75-92
        from apps.card_designs.cards import document_for

        pages = 2 if document_for("member_card", card)["back_enabled"] else 1
        return {}, {"preset": "sheet", "card_ids": [card.pk]}, pages
    return {}, None, card


def assert_control(case, response, witness):
    # 1290 sweep: match the active card, scan result, reviewed state or newly issued credential to its selector; backend/apps/makerspaces/member_card_admin_views.py:81-91,218-226 and backend/apps/admin_api/views_member_claim.py:44-67
    data = getattr(response, "data", None)
    if case == LIST:
        assert (witness.pk, witness.membership_id) in {(row["id"], row["membership_id"]) for row in data["results"]}
    elif case == SHEET:
        from pypdf import PdfReader

        assert response["Content-Disposition"] == 'attachment; filename="member-cards.pdf"'
        assert len(PdfReader(BytesIO(response.content)).pages) == witness
    elif case == PHOTO:
        assert (data["id"], data["photo_set"], data["photo_review_state"]) == (witness.pk, True, "approved")
    elif case == RESOLVE:
        assert (data["outcome"], data["card_id"], data["membership_id"]) == ("ok", witness.pk, witness.membership_id)
    elif case == PRESENCE:
        assert data["session_id"] > 0 and data["account_id"] == witness.membership.user_id
    elif case[1] == "GET":
        assert witness in {row["id"] for row in data}
        assert all("code" not in row for row in data)
    else:
        assert data["membership_id"] == witness and data["code"].startswith(f"MC1-{data['id']}-")
