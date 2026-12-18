"""D07 inventory lane E, part 7 (CEN-AE): the owner page editor and its assets (makerspace and organization), made by the real
services (`public_page_services.save`, `change_handle`, `public_page_assets.upload`). Importing this module never touches the database.

Request facts are read BEFORE the state builders, so `page_state` (idempotent) runs from the facts as well and the optimistic-lock
`version` / `draft_revision_id` they return are the ones of the page the builder then finds. The organization editor is a
platform-host surface: `test_inv_lane_e_03_D07` sets `HTTP_HOST` `localhost` on the client for these routes, as the org-page census does.
"""
PREFIXES = ("makerspace-public-page-", "organization-public-page-")


def _short(operation):
    return operation.name.split(":")[-1]


def is_page_route(operation):
    return _short(operation).startswith(PREFIXES)


def _kind(operation):
    return "organization" if _short(operation).startswith("organization-") else "makerspace"


def _owner_id(operation, world):
    if _kind(operation) == "makerspace":
        return world.space.pk
    from tests.census.inv_lane_e_01_D07 import _organization
    return _organization(world).pk


def page_state(operation, world, *, with_asset=False):
    """The owner's draft saved, a handle claimed and (on asset routes) one uploaded image. Returns the editor state."""
    from apps.makerspaces import public_page_assets as assets
    from apps.makerspaces import public_page_services as services
    from apps.makerspaces.public_page_contract import empty_document
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    kind, owner = _kind(operation), _owner_id(operation, world)
    state = services.read_editor(kind, owner, actor=world.actor)
    with boundary_tenant_write(world.space.pk):
        if state["draft_revision_id"] is None:
            state = services.save(kind, owner, actor=world.actor, version=state["version"], document=empty_document(kind))
        if state["handle"] is None:
            state = services.change_handle(kind, owner, actor=world.actor, version=state["version"], handle=f"d07e-{kind}-{owner}")
        if with_asset and not state["assets"]:
            from django.core.files.uploadedfile import SimpleUploadedFile
            from tests.census.assertions_census_D07 import rollback_block
            from tests.census.test_org_page_matrix_census_D07 import _png
            with rollback_block():
                assets.upload(kind, owner, actor=world.actor, version=state["version"],
                              file=SimpleUploadedFile("d07.png", _png(), "image/png"), alt_text="D07 image")
            state = services.read_editor(kind, owner, actor=world.actor)
    return state


def page_facts(operation, world):
    if not is_page_route(operation) or operation.method == "GET":
        return {}
    name = _short(operation)
    state = page_state(operation, world, with_asset=name.endswith(("-asset", "-assets")))
    values = {"version": state["version"]}
    if name.endswith("-publish"):
        values["draft_revision_id"] = str(state["draft_revision_id"])
    if name.endswith("-editor") or name.endswith("-preview"):
        values["document"] = state["document"]
    if name.endswith("-handle") and operation.method == "PUT":
        values["handle"] = f"d07e-new-{_kind(operation)}-{_owner_id(operation, world)}"
    if name.endswith("-assets"):
        values["alt_text"] = "D07 image"
    return values


def page_builder(operation, world):
    if not is_page_route(operation):
        return {}
    state = page_state(operation, world, with_asset=_short(operation).endswith(("-asset", "-assets")))
    if _short(operation).endswith("-asset") and state["assets"]:
        return {"asset_id": state["assets"][0]["id"]}
    return {}


BUILDERS = [page_builder]
FACTS = [page_facts]
