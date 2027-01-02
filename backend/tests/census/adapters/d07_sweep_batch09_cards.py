"""Live member cards, requester-owned jobs and consented originals."""
from dataclasses import replace


JOBS = "admin-member-card-jobs"
PHOTO = ("admin-member-card-photo", "PUT")
CUTOUT = {("admin-member-card-photo-cutout", method) for method in ("DELETE", "PATCH", "POST")}
MEDIA = CUTOUT | {PHOTO}
CASES = MEDIA | {(JOBS, "GET"), (JOBS, "POST")}


def own_job(world, card, actor):
    # 1290 sweep: the job list only projects jobs owned by the authenticated actor; backend/apps/card_designs/views_jobs.py:54-58
    from apps.card_designs.jobs import enqueue

    row, created = enqueue(actor, world.space, "email", scope="member_cards", targets=[card.pk],
                           params={"explicit": False})
    assert created
    return card, row


def command(case, world, objects):
    # 1290 sweep: issue a real card linked to a live membership for targets and uploads; backend/apps/card_designs/views_jobs.py:27-40,64-76 and views_staff_photo.py:87-116
    from tests.census.adapters.d07_sweep_batch04_cards import new_card
    from tests.census.adapters.d07_sweep_batch05_cards import cutout

    card = new_card(world)
    if case in CUTOUT:
        return cutout(world, card, case[1], objects, kind="member_card")
    if case == PHOTO:
        return {"pk": card.pk}, photo_body(card, objects), card
    if case[1] == "POST":
        return {}, {"kind": "email", "card_ids": [card.pk]}, card
    return {}, None, own_job(world, card, world.actor)


def photo_body(card, objects):
    # 1273 lane 5: a member card's staff upload finalizes through member_card_storage, whose key prefix is member-cards/<makerspace>/
    from uuid import uuid4

    from apps.evidence.storage import staging_key
    from tests.census.adapters.d07_state_builders import png_bytes

    data = png_bytes()
    key = f"member-cards/{card.makerspace_id}/{uuid4().hex}"  # the key member_card_storage._final_key mints
    objects[staging_key(key)] = data
    return {"object_key": key, "content_type": "image/png", "holder_consented": True}


def for_actor(case, prepared, witness, world, actor, objects):
    # 1290 sweep: give any admitted peer their own job and fresh staged card photo; backend/apps/card_designs/views_jobs.py:54-58 and photos.py:73-116
    if case == (JOBS, "GET"):
        return prepared, own_job(world, witness[0], actor)
    if case == PHOTO:
        prepared = replace(prepared, body=photo_body(witness, objects))
    return prepared, witness


def assert_control(case, response, witness):
    # 1290 sweep: verify exact card job targets and the cut-out state transition; backend/apps/card_designs/views_jobs.py:54-76 and views_cutout.py:55-74
    data = response.data
    if case == PHOTO:
        assert data == {"photo_set": True}
    elif case in CUTOUT:
        state, use = {"DELETE": ("none", "original"), "PATCH": ("done", "cutout"),
                      "POST": ("queued", "original")}[case[1]]
        assert (data["state"], data["use"]) == (state, use)
    elif case[1] == "GET":
        _card, job = witness
        assert (job.pk, "member_cards", 1) in {(row["id"], row["scope"], row["total"]) for row in data}
    else:
        assert (data["scope"], data["kind"], data["state"], data["total"]) == ("member_cards", "email", "queued", 1)
