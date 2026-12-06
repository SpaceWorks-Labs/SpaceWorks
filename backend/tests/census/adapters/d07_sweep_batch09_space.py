"""Makerspace settings, media and member projections for the D07 home control."""


ARCHIVE = ("admin-makerspace-archive-requests", "GET")
EMAIL = ("admin-makerspace-email-test", "POST")
KEY_EVENTS = ("admin-makerspace-key-events", "GET")
NOTICE = ("admin-makerspace-public-closed-notice", "GET")
MOVE = ("admin-makerspace-selfhost-move-request", "GET")
ACTIVITY = ("admin-member-activity", "GET")
LEGAL = {("admin-makerspace-legal-page", method) for method in ("GET", "PUT")}
IMAGES = {("admin-makerspace-" + image, method) for image in ("cover", "logo") for method in ("POST", "PUT")}
CASES = LEGAL | IMAGES | {ARCHIVE, EMAIL, KEY_EVENTS, NOTICE, MOVE, ACTIVITY}
MARKER = "D07 makerspace fixture"
SMTP_HOST = "d07-smtp.example.test"
SMTP_FROM = "d07-smtp@example.test"


def image_command(case, world, objects):
    # 1290 sweep: reserve and upload a valid PNG under this space's public-image prefix; backend/apps/admin_api/views_makerspace_images.py:67-93,105-170
    from apps.inventory import public_image_storage as storage
    from tests.census.adapters.d07_state_builders import png_bytes

    content = png_bytes()
    body = {"content_type": "image/png", "filename": "d07-space.png", "size": len(content)}
    if case[1] == "PUT":
        ext = storage.ext_for(body["content_type"], body["filename"])
        key = storage.build_object_key("makerspace", world.space.pk, ext)
        storage.presigned_upload(key, body["content_type"], exact_bytes=body["size"])
        objects[staging_locator(key)] = (content, body["content_type"])
        body = {"object_key": key}
    return {}, body, world.space.pk


def staging_locator(key):
    # 1290 sweep: use the actual presign bucket and key in either storage configuration; backend/apps/inventory/public_image_cloud.py:12-19
    from django.conf import settings
    from apps.inventory.public_image_storage import staging_key
    from apps.storage_capabilities.presigning import public_image_staging

    if settings.STORAGE_CAPABILITIES_FILE:
        locator = public_image_staging(key, private_bucket=settings.AWS_STORAGE_BUCKET_NAME)
        return locator.bucket, locator.key
    return settings.PUBLIC_IMAGE_BUCKET, staging_key(key)


def command(case, world, objects):
    actor, space = world.actor, world.space
    if case in IMAGES:
        return image_command(case, world, objects)
    if case == ARCHIVE:
        # 1290 sweep: seed the pending request via the same writer as POST; backend/apps/admin_api/views_archive_requests.py:106-119,143-153
        from apps.makerspaces.archive_requests import create

        return {}, None, create(space, actor, MARKER)
    if case == EMAIL:
        # 1290 sweep: configure a space SMTP endpoint so the live verification path can run; backend/apps/integrations/mail_providers/probe_space.py:27-54
        from apps.makerspaces.models import Makerspace

        Makerspace.objects.filter(pk=space.pk).update(email_provider="", smtp_host=SMTP_HOST, smtp_port=587,
                                                      smtp_from_email=SMTP_FROM, smtp_use_tls=True, smtp_use_ssl=False)
        return {}, None, None
    if case == KEY_EVENTS:
        # 1290 sweep: expose a queued reindex job produced by the key rotation service; backend/apps/encryption/rotation.py:88-102 and key_events.py:58-70
        from apps.encryption.rotation import start_search_key_rotation

        return {}, None, start_search_key_rotation(actor, space)
    if case in LEGAL:
        # 1290 sweep: bind a real legal-page slug and verify the per-space override branch; backend/apps/operations/views_legal.py:47-50,129-147
        from apps.makerspaces.models import Makerspace
        from apps.operations.legal_pages import set_space_override

        if case[1] == "GET":
            set_space_override(Makerspace.objects.get(pk=space.pk), "privacy", MARKER)
        return {"slug": "privacy"}, {"markdown": MARKER} if case[1] == "PUT" else None, space.pk
    if case == NOTICE:
        # 1290 sweep: populate the notice through the audited settings writer; backend/apps/makerspaces/closed_notice.py:50-72,92-95
        from apps.makerspaces.closed_notice import save_notice

        save_notice(actor, space, {"public_closed_notice": MARKER})
        return {}, None, MARKER
    if case == MOVE:
        # 1290 sweep: seed the latest real requested move; backend/apps/tenant_migration/selfhost_move.py:41-57
        from apps.tenant_migration.selfhost_move import request_move

        return {}, None, request_move(actor, space, MARKER)
    # 1290 sweep: bind a local community member independently of staff actor and probe placeholders; backend/apps/admin_api/views_member_activity.py:95-106
    from tests.census.adapters.d07_sweep_batch06_events import member

    person = member(world, "activity")
    return {"user_id": person.pk}, None, person


def assert_control(case, prepared, response, witness):
    # 1290 sweep: bind each response to the seeded resource or verified command; backend/apps/admin_api/views_member_activity.py:101-106 and backend/apps/admin_api/views_space_email_test.py:43-52
    data = response.data
    if case in IMAGES:
        from apps.inventory import public_image_storage as storage

        if case[1] == "POST":
            key = data["object_key"]
            assert key.startswith(f"makerspace/{witness}/") and key.endswith(".png")
            _bucket, staged = staging_locator(key)
            assert data.get("fields", {}).get("key") == staged or data["url"].endswith("/" + staged)
        else:
            field = "logo_url" if case[0].endswith("logo") else "cover_image_url"
            assert (data["id"], data[field]) == (witness, storage.public_url(prepared.body["object_key"]))
    elif case == ARCHIVE:
        assert (witness.pk, MARKER) in {(row["id"], row["reason"]) for row in data}
    elif case == EMAIL:
        assert (data["accepted"], data["code"], data["smtp_verified"]) == (True, "provider_accepted", True)
        assert data["smtp_verified_at"]
    elif case == KEY_EVENTS:
        assert (witness.pk, "search_reindex") in {(row["id"], row["kind"]) for row in data["results"]}
    elif case in LEGAL:
        assert (data["slug"], data["source"], data["markdown"]) == ("privacy", "space", MARKER)
    elif case == NOTICE:
        assert data == {"public_closed_notice": witness, "public_reopens_on": None}
    elif case == MOVE:
        assert (str(data["request"]["id"]), data["request"]["status"]) == (str(witness.pk), str(witness.status))  # the API renders the UUID as text
    else:
        assert (data["member_id"], data["is_member"]) == (witness.pk, True)
