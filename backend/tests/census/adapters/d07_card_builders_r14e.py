"""Round 14 lane E subject builders: card badges, holder preview, card jobs, bulk photo batches, the organisation default.

Each builder follows `d07_subject_builders_r13`: `fn(operation, world) -> path bindings` (`{}` when the operation is not its
family), the subject is made by the writer production uses under `boundary_tenant_write` and cached in `world.objects`
under a `d07_*` key, and the HTTP control runs in a rolled-back savepoint so every role probe sees the same subject.
"""
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter

BADGE_ROUTES = frozenset({"admin-card-design-badge-convert", "admin-card-design-badge-export",
                          "admin-card-design-badge-import"})
JOB_ROUTES = frozenset({"admin-card-job", "admin-card-job-cancel", "admin-card-job-result"})
BATCH_ROUTES = frozenset({"admin-card-photo-batch", "admin-card-photo-batch-files", "admin-card-photo-batch-item",
                          "admin-card-photo-batch-apply"})


def _png(size=64):
    from io import BytesIO
    from PIL import Image
    buffer = BytesIO()
    Image.new("RGB", (size, size), (20, 120, 200)).save(buffer, "PNG")
    return buffer.getvalue()


def badge_design(operation, world):
    """A structured badge (`badge_v1`) event-card design of the space's event, written through `designs.save`.

    The badge routes are event-card only (`_badge_design` 404s any other domain) and need a structured source for export
    and convert, so the design is seeded exactly as `EventBadgeDesignRoleView` seeds the attendee badge."""
    if operation.bare_name not in BADGE_ROUTES:
        return {}
    row = world.objects.get("d07_badge_design")
    if row is None:
        from apps.card_designs import badge_format, designs, resolution
        from apps.events.models import Event
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        from tests.census.adapters.d07_models import local_row
        event = local_row(Event, world)
        with boundary_tenant_write(world.space.pk):
            row, _created = resolution.get_or_create(world.space, "event_card", actor=world.actor, event=event)
            settings = badge_format.default_settings(event.title, world.space.name)
            document = designs.validated(world.space.pk, {"version": 2, "source": {"format": "badge_v1",
                                                                                  "settings": settings}},
                                         check_contrast=False, domain="event_card")
            row = designs.save(world.actor, row, document, expected_revision=row.revision)
        world.objects["d07_badge_design"] = row
    return {"pk": row.pk}


def holder_values(operation, world):
    """`<int:pk>` is the space's member-card design and `<int:holder_id>` a LIVE member card it prints."""
    if operation.bare_name != "admin-card-design-holder-values":
        return {}
    from apps.card_designs.models import CardDesign
    from apps.makerspaces.models import MemberCard
    from tests.census.adapters.d07_models import local_row
    design = local_row(CardDesign, world)
    card = local_row(MemberCard, world)
    return {"pk": design.pk, "holder_id": card.pk}


def card_job(operation, world):
    """A FINISHED bulk job requested by the Space Manager control actor, run through the real chunk runner.

    One finished job serves the three routes: it is readable, cancelling a finished job is the writer's own no-op answer, and
    only a succeeded job has a result file. The requester is the actor, which is exactly the `requester_only` contract."""
    if operation.bare_name not in JOB_ROUTES:
        return {}
    row = world.objects.get("d07_card_job")
    if row is None:
        from apps.card_designs import jobs
        from apps.card_designs.job_runner import run_chunk
        from apps.card_designs.models import CardJob
        from apps.makerspaces.models import MemberCard
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        from tests.census.adapters.d07_models import local_row
        card = local_row(MemberCard, world)
        with boundary_tenant_write(world.space.pk):
            row, _created = jobs.enqueue(world.actor, world.space, "bulk_sheet", scope="member_cards", targets=[card.pk],
                                         params={"paper": "a4", "order": "duplex", "crop_marks": True}, revision=[])
            for _ in range(10):
                if not run_chunk(row.pk):
                    break
            row = CardJob.objects.get(pk=row.pk)
        if row.state != CardJob.State.SUCCEEDED or not row.result_key:
            raise UnsupportedAdapter(f"card job did not finish: state={row.state} error={row.error_code}")
        world.objects["d07_card_job"] = row
    return {"pk": row.pk}


def photo_batch(operation, world):
    """An OPEN member-card photo batch holding one photo matched to a live card (chosen to apply).

    Built by the writers production uses: `service.create` (holders confirmed), `add_files` (the photo is named after the
    holder, so `HolderIndex` matches it), through the intake guards and the storage reservation."""
    if operation.bare_name not in BATCH_ROUTES:
        return {}
    batch = world.objects.get("d07_photo_batch")
    if batch is None:
        from django.core.files.uploadedfile import SimpleUploadedFile
        from apps.card_designs import photo_batch as service, photo_batch_holders as roster
        from apps.makerspaces.models import MemberCard
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        from tests.census.adapters.d07_models import local_row
        local_row(MemberCard, world)
        with boundary_tenant_write(world.space.pk):
            batch = service.create(world.actor, world.space, "member_card", None, holders_consented=True,
                                   remove_backgrounds=False)
            people = roster.holders(batch, world.space, None)
            if not people:
                raise UnsupportedAdapter("the space holds no live member card for the photo batch to match")
            holder = people[0]
            name = str(holder["number"] or holder["name"])
            service.add_files(batch, world.space, None, [SimpleUploadedFile(name + ".png", _png(), "image/png")])
        item = batch.items.order_by("position").first()
        if item is None or item.decision not in ("apply", "replace"):
            raise UnsupportedAdapter(f"the photo named {name!r} was not matched to a card (item={item!r})")
        world.objects["d07_photo_batch"] = batch
        world.objects["d07_photo_batch_item"] = item
    item = world.objects["d07_photo_batch_item"]
    return {"batch_id": batch.pk, "item_id": item.pk}


def organisation_default(operation, world):
    """An organisation that OWNS the home space (`organization_for` / `can_manage` read the owner links), with its default
    member-card design written by `org_default.create` (a read of `null` has no result witness)."""
    if operation.bare_name != "admin-organization-member-card-design":
        return {}
    org = world.objects.get("d07_card_org")
    if org is None:
        from apps.organizations.models import Organization, OrganizationMakerspace
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        with boundary_tenant_write(world.space.pk):
            org = Organization.objects.create(name="D07 card org", slug="d07-card-org")
            OrganizationMakerspace.objects.create(organization=org, makerspace=world.space,
                                                  relationship="owner", created_by=world.actor)
            from apps.card_designs import org_default
            org_default.create(world.actor, org)
        world.objects["d07_card_org"] = org
    return {"organization_id": org.pk}


def bundled_font(operation, world):
    # 1290 sweep: address a shipped font file through the normal catalogue; backend/apps/card_designs/views_assets.py:135-144
    if operation.bare_name != "admin-card-design-font-file":
        return {}
    from apps.card_designs import fonts
    from apps.card_designs.models import CardDesign
    from tests.census.adapters.d07_models import local_row

    return {"pk": local_row(CardDesign, world).pk, "family_slug": fonts.slug("Outfit"), "weight": 400}


BUILDERS = (badge_design, holder_values, card_job, photo_batch, organisation_default, bundled_font)


def route_facts(operation, world):
    """Body facts the sampler cannot derive (the serializer still validates them)."""
    # 1290 sweep: submit one CSV row through the JSON dry-run contract; backend/apps/card_designs/views_library.py:74-84
    if operation.bare_name == "admin-card-design-csv-merge" and operation.method == "POST":
        return {"csv": "name,role\nD07 Census,Participant\n", "dry_run": True}
    if operation.bare_name == "admin-card-design-badge-import":
        from apps.card_designs import badge_format, badge_import
        return {"file": badge_import.export(badge_format.default_settings("D07 event", world.space.name))}
    if operation.bare_name == "admin-card-photo-batch-item":
        return {"decision": "skip"}
    if operation.bare_name == "admin-card-photo-batches":
        return {"kind": "member_card", "holders_consented": True, "remove_backgrounds": False}
    return {}
