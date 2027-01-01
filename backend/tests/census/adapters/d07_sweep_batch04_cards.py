"""Card subjects and documents for the D07 role controls."""
from contextlib import contextmanager
from datetime import timedelta
from io import BytesIO
from unittest.mock import Mock, patch
from uuid import uuid4


DECISIONS = frozenset({"admin-card-design-approve", "admin-card-design-reject"})
# 1290 sweep: bind submit to an event design whose editor needs approval; backend/apps/card_designs/authority.py:36-41 and approval.py:68-74
SUBMIT = ("admin-card-design-submit", "POST")
SUBMIT_EDITOR_POLICY = frozenset({("grant", frozenset({"manage_events"}))})
ARTWORK = frozenset({"admin-card-design-asset-finalize", "admin-card-design-asset-library"})
DESIGN_COMMANDS = frozenset({
    ("admin-card-design", "DELETE"), ("admin-card-design", "PUT"),
    ("admin-card-design-apply-template", "POST"), ("admin-card-design-archive", "POST"),
    ("admin-card-design-font-prepare", "POST"), ("admin-card-design-holders", "GET"),
    ("admin-card-design-import", "POST"), ("admin-card-design-preview", "POST"),
    ("admin-card-templates", "POST"), ("admin-card-template-import", "POST"),
})
TITLE_COMMANDS = frozenset({("admin-card-design-titles", "GET"), ("admin-card-designs", "POST")})
NUMBER = ("admin-card-number-schemes", "PUT")
VERIFY = ("admin-card-verification-staff", "GET")
CASES = DESIGN_COMMANDS | TITLE_COMMANDS | {NUMBER, SUBMIT, VERIFY} | {
    ("admin-card-design-asset-finalize", "POST"), ("admin-card-design-asset-library", "GET"),
} | {(name, "POST") for name in DECISIONS}


@contextmanager
def artwork_storage():
    # 1290 sweep: issue a staging URL into a local bucket, then keep real reservation, image processing and finalization; backend/apps/card_designs/assets.py:24-63 and storage.py:25-49,68-104
    from botocore.exceptions import ClientError
    from apps import private_uploads
    from apps.card_designs import storage
    from apps.evidence import storage as evidence

    objects = {}

    def sign(_signer, *, backend_client, bucket, key, content_type, max_bytes, ttl, requested, exact_bytes=None):
        assert backend_client is client and bucket and key.startswith("staging/card-assets/")
        assert content_type == "image/png" and 0 < exact_bytes <= max_bytes
        return {"method": "PUT", "url": f"https://storage.example.test/{key}"}

    def get(*, Bucket, Key):
        if Key not in objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": BytesIO(objects[Key])}

    def put(*, Bucket, Key, Body, ContentType):
        assert Key.startswith("card-assets/") and ContentType == "image/png"
        objects[Key] = Body

    def delete(_client, *, bucket, key, **_more):
        objects.pop(key, None)

    client = Mock(put_object=Mock(side_effect=put), get_object=Mock(side_effect=get))
    with patch.object(private_uploads, "presign_upload", sign), patch.object(evidence, "_client", return_value=client), \
            patch.object(evidence, "_public_client", return_value=client), patch.object(storage, "_client", return_value=client), \
            patch("apps.object_storage.delete_all_versions", side_effect=delete):
        yield objects


def artwork(world, name, objects):
    # 1290 sweep: the finalize route receives an unconsumed UUID and the library receives ready art; backend/apps/card_designs/assets.py:24-63 and asset_library.py:38-42
    from apps.card_designs import assets, resolution
    from apps.card_designs.models import CardDesignAsset
    from apps.evidence.storage import staging_key
    from tests.census.adapters.d07_state_builders import png_bytes

    design, _ = resolution.get_or_create(world.space, "member_cards", actor=world.actor)
    data = png_bytes()
    asset_id = assets.presign(world.actor, world.space, "background", "image/png", size=len(data))["asset_id"]
    asset = CardDesignAsset.objects.get(asset_id=asset_id)
    objects[staging_key(asset.object_key)] = data
    if name.endswith("finalize"):
        return {"pk": design.pk}, {"asset_id": asset_id}, asset_id
    assets.finalize(world.actor, world.space, asset_id)
    return {"pk": design.pk}, None, asset_id


def new_title(world):
    # 1290 sweep: the title list and override creation both need a live local title; backend/apps/card_designs/title_cards.py:21-38 and views_designs.py:57-69
    from apps.makerspaces.membership_titles import save_title

    return save_title(world.actor, world.space, {"name": f"D07 title {uuid4().hex[:8]}"})


def new_card(world):
    # 1290 sweep: issue a live card with a community membership, desk QR and verification lifecycle; backend/apps/makerspaces/member_card_services.py:70-108
    from apps.makerspaces.member_card_services import issue_card
    from tests.rbac_f6_helpers import community_member

    member = community_member(world.space, f"d07-card-holder-{uuid4().hex[:8]}")
    return issue_card(world.actor, member)


def event_design_requiring_approval(world):
    # 1290 sweep: enable event-level approval and leave the design ready for HTTP submission; backend/apps/card_designs/approval.py:29-47,68-74 and designs.py:118-133
    from apps.card_designs import approval, resolution
    from apps.events.services_event_details import create_event
    from django.utils import timezone

    starts = timezone.now() + timedelta(days=1)
    event = create_event(makerspace=world.space, actor=world.actor, title="D07 card approval", description="",
                         starts_at=starts, ends_at=starts + timedelta(hours=1), location="Workshop", capacity=8,
                         is_public=False)
    approval.set_level(world.actor, world.space, "event", True, event=event)
    design, _ = resolution.get_or_create(world.space, "event_card", actor=world.actor, event=event)
    return design


def decision(world, editor):
    # 1290 sweep: a real non-approver event editor submits the current revision before the manager decides; backend/apps/card_designs/approval.py:68-74 and designs.py:118-159
    from apps.card_designs import designs
    from apps.card_designs.authority import require_edit

    design = event_design_requiring_approval(world)
    designs.submit(editor, require_edit(editor, design))
    return {"pk": design.pk}, {"note": "D07 approval decision"}, design


def design_command(world, case):
    from apps.card_designs import design_file, resolution, templates, templates_files
    from apps.card_designs.default_templates import build

    name, method = case
    overrides = {"title": new_title(world)} if method == "DELETE" or name.endswith("archive") else {}
    # 1290 sweep: a local event design is editable by both roles admitted to template creation; backend/apps/card_designs/views_templates.py:42-55, template_access.py:56-62 and authority.py:24-41
    domain = "event_card" if name == "admin-card-templates" else "member_cards"
    design, _ = resolution.get_or_create(world.space, domain, actor=world.actor, **overrides)
    bound = {"pk": design.pk}
    # 1290 sweep: supply a current revision, built-in document, exported design file or actual local design ID; backend/apps/card_designs/views_designs.py:81-102, views_design_actions.py:108-116,136-161 and views_templates.py:42-55,78-85,148-157
    if case == ("admin-card-design", "PUT"):
        return bound, {"document": build("bold", design.domain), "revision": design.revision,
                       "name": "D07 revised design"}, design
    if name.endswith("preview"):
        return bound, {"document": design.document, "format": "png"}, design
    if name.endswith("apply-template"):
        return bound, {"template": "builtin:studio_lanyard:light", "expected_revision": design.revision}, design
    if name.endswith("font-prepare"):
        # 1290 sweep: select a vendored family with no fetchable weights; backend/apps/card_designs/fonts.py:39-45 and font_fetch.py:29-38,125-132
        return bound, {"family": "Gilroy Light"}, design
    if name.endswith("holders"):
        # 1290 sweep: the picker projects unrevoked cards with a local membership; backend/apps/card_designs/holder_samples.py:36-58 and views_history.py:78-84
        return bound, None, new_card(world)
    if name == "admin-card-design-import":
        return bound, {"file": design_file.export(design)}, design
    if name == "admin-card-template-import":
        row = templates.create_from_design(world.actor, world.space, design, f"D07 source {uuid4().hex[:8]}")
        file = templates_files.export_file(world.space, row)
        file["name"] = "D07 imported template"
        return {}, {"file": file}, design
    if name == "admin-card-templates":
        return {}, {"name": "D07 saved template", "design_id": design.pk}, design
    return bound, None, design


def command(op, world, editor, objects):
    from apps.card_designs import tokens
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    case = op.bare_name, op.method
    with boundary_tenant_write(world.space.pk):
        if case in TITLE_COMMANDS:
            title = new_title(world)
            body = {"title_id": title.pk} if op.method == "POST" else None
            return {}, body, title
        if case == NUMBER:
            # 1290 sweep: use one valid sequence token and a real numbering prefix; backend/apps/card_designs/views_title_cards.py:90-94,111-121 and numbering.py:35-48
            return {}, {"prefix": "D07", "pattern": "{PREFIX}-{SEQ:4}"}, None
        if case == VERIFY:
            # 1290 sweep: opt the fixture into public verification before issue, then use the minted token; backend/apps/card_designs/holders_member.py:135-137, lifecycle.py:17-19 and views_verify_staff.py:58-71
            from apps.makerspaces.models import MemberCardSettings

            MemberCardSettings.objects.update_or_create(makerspace=world.space, defaults={"public_verify": True})
            card = new_card(world)
            return {"token": tokens.live("member_card", card).token}, None, card
        if case == SUBMIT:
            # 1290 sweep: send only the design id to the bodyless submit action; backend/apps/card_designs/views_design_actions.py:39-47
            design = event_design_requiring_approval(world)
            return {"pk": design.pk}, None, design
        if op.bare_name in DECISIONS:
            return decision(world, editor)
        if op.bare_name in ARTWORK:
            return artwork(world, op.bare_name, objects)
        return design_command(world, case)


def assert_control(op, prepared, response, witness):
    # 1290 sweep: match the returned cards, approval revision, asset UUID and saved document to their owned inputs; backend/apps/card_designs/views_design_actions.py:23-26,50-70,100-121 and views_library.py:29-36
    case = op.bare_name, op.method
    if case not in CASES:
        return
    name, method = case
    data = getattr(response, "data", None)
    if name in DECISIONS:
        assert (data["id"], data["status"]) == (witness.pk, "published" if name.endswith("approve") else "draft")
    elif case == SUBMIT:
        # 1290 sweep: require a pending approval for the addressed design and current revision; backend/apps/card_designs/designs.py:124-131 and serializers.py:52-54
        pending = data["pending_approval"]
        assert (data["id"], data["status"], pending["revision"], pending["decision"]) == (
            witness.pk, "pending_approval", witness.revision, "pending")
    elif name in ARTWORK:
        if method == "GET":
            assert witness in {str(row["asset_id"]) for row in data["results"]}
        else:
            assert (str(data["asset_id"]), data["ready"]) == (witness, True)
    elif name == "admin-card-design-holders":
        assert (witness.pk, "member_card") in {(row["id"], row["kind"]) for row in data["results"]}
    elif name == "admin-card-design-titles":
        assert witness.pk in {row["title_id"] for row in data}
    elif name == "admin-card-designs":
        assert data["title_id"] == witness.pk
    elif case == VERIFY:
        assert (data["makerspace_id"], data["membership_id"]) == (witness.makerspace_id, witness.membership_id)
    elif case == NUMBER:
        assert (data["draft_prefix"], data["draft_pattern"], data["pending"]) == (
            prepared.body["prefix"], prepared.body["pattern"], True)
    elif name == "admin-card-design-preview":
        assert response.content.startswith(b"\x89PNG\r\n\x1a\n")
    elif name == "admin-card-design-font-prepare":
        assert (data["family"], data["pending_weights"], data["state"]) == (prepared.body["family"], [], "bundled")
    elif name == "admin-card-design-archive":
        assert data["id"] == witness.pk and data["archived_at"] is not None
    elif name in {"admin-card-design-apply-template", "admin-card-design-import"}:
        assert data["design"]["id"] == witness.pk
    elif name in {"admin-card-templates", "admin-card-template-import"}:
        assert data["source"] == "space" and data["document"]["version"] == 3
    elif method == "PUT":
        assert (data["id"], data["name"], data["revision"]) == (witness.pk, prepared.body["name"], witness.revision + 1)
