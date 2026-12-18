"""D07 inventory lanes A and E, part 11 (CEN-AE): upload, kit, booking-website and loan builders made by the real writers.
Importing this module never touches the database.

* uploads: the browser's PUT to the presigned URL is what puts the bytes at the STAGING key, so the request facts stage a real PNG
  into the test's in-memory bucket (`inv_lane_a_07_D07.stage`); the attach routes then run their real validators. Public-image routes
  (profile image, project banner/gallery) use the account key namespace and `public_images` doubles that storage;
* equipment kit: `equipment_kit_services.create_template` + `set_flag(published_for_contexts)`;
* published booking website: `services_website.save_content` / `set_release` (+ `upload_asset` for the image route);
* loan renew: the census loan made an ISSUED loan with a due date under an AUTO renewal policy (fixture update, as other lanes do for
  states whose writer needs a whole workflow).
"""
KIT_ROUTES = frozenset({"equipment-kit-detail", "equipment-kit-public-detail"})
SITE_ROUTES = frozenset({"public-booking-website", "public-booking-website-image"})
PUBLIC_IMAGE_ROUTES = frozenset({"member-profile-image", "member-project-banner", "member-project-gallery"})


def _short(operation):
    return operation.name.split(":")[-1]


def _write(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def upload_facts(operation, world):
    """Facts run BEFORE the builders: stage the bytes and name the key the route will look for."""
    name = _short(operation)
    if name == "member-card-photo" and operation.method == "PUT":
        from uuid import uuid4
        from tests.census.inv_lane_a_07_D07 import png, stage
        key = f"member-cards/{world.space.pk}/{uuid4().hex}"
        stage(key, png())
        return {"object_key": key, "content_type": "image/png", "consent": True}
    if name == "member-profile-image" and operation.method == "POST":
        return {"filename": "d07.png", "content_type": "image/png", "size": 1000}
    if name in PUBLIC_IMAGE_ROUTES and operation.method in {"PUT", "POST"} and not (name == "member-profile-image" and operation.method == "POST"):
        from apps.inventory import public_image_storage
        from apps.makerspaces import profile_images
        from tests.census.inv_lane_a_07_D07 import CURRENT, png
        key = public_image_storage.build_object_key(profile_images.ACCOUNT_KIND, world.actor.pk, "png")
        CURRENT["bucket"].objects[key] = png()
        return {"object_key": key}
    return {}


def kit(operation, world):
    if _short(operation) not in KIT_ROUTES:
        return {}
    key = "d07_kit"
    if world.objects.get(key) is None:
        from apps.inventory import equipment_kit_services
        from apps.inventory.models import InventoryProduct
        from tests.census.adapters.d07_models import local_row
        from tests.census.inv_lane_e_05_D07 import _switch
        _switch(world, modules=("staff_admin",))
        product = local_row(InventoryProduct, world)
        with _write(world):
            InventoryProduct.objects.filter(pk=product.pk).update(is_consumable=False, is_archived=False, is_public=True)
            template, _version = equipment_kit_services.create_template(
                actor=world.actor, makerspace_id=world.space.pk, name="D07 kit",
                lines=[{"product_id": product.pk, "quantity_per_person": 1, "kind": "returnable"}])
            template = equipment_kit_services.set_flag(
                actor=world.actor, makerspace_id=world.space.pk, template_id=template.pk, expected_revision=template.revision,
                field="published_for_contexts", value=True)
        world.objects[key] = template
    return {"kit_id": world.objects[key].pk}


def booking_website(operation, world):
    if _short(operation) not in SITE_ROUTES:
        return {}
    from apps.bookings import services_website as site
    from apps.bookings import services_website_assets as assets
    from apps.bookings.models import BookableSpace
    from apps.bookings.models_website import BookingResourcePage, BookingResourcePageSection
    from tests.census.adapters.d07_models import local_row
    from tests.census.inv_lane_e_05_D07 import _switch
    _switch(world, modules=("bookings",), features=("bookings.website",))
    room = local_row(BookableSpace, world)
    with _write(world):
        BookableSpace.objects.filter(pk=room.pk).update(is_public=True, is_active=True)
        room.refresh_from_db()
        page = BookingResourcePage.objects.filter(space=room).first()
        if page is None or not page.released:
            asset_id = None
            if _short(operation).endswith("image"):
                from django.core.files.uploadedfile import SimpleUploadedFile
                from tests.census.inv_lane_a_07_D07 import png
                asset_id = assets.upload_asset(room, actor=world.actor, alt_text="D07 photo",
                                               file=SimpleUploadedFile("d07.png", png(), "image/png")).pk
            page = BookingResourcePage.objects.filter(space=room).first()
            section = {"kind": BookingResourcePageSection.Kind.values[0], "slug": "intro", "title": "D07", "body": "D07 body",
                       "url": "", "asset_id": asset_id, "visibility": "published", "position": 0}
            site.save_content(room, actor=world.actor, data={"revision": page.revision if page else 0, "sections": [section]})
            page = BookingResourcePage.objects.get(space=room)
            site.set_release(room, actor=world.actor, data={"revision": page.revision, "released": True})
    out = {"public_token": room.public_token}
    if asset_id_of(room) is not None:
        out["asset_id"] = asset_id_of(room)
    return out


def asset_id_of(room):
    from apps.bookings.models_website import BookingResourcePageAsset
    row = BookingResourcePageAsset.objects.filter(page__space=room).order_by("pk").first()
    return row.pk if row else None


def renewable_loan(operation, world):
    if operation.bare_name != "staff-loan-renew":
        return {}
    from datetime import timedelta
    from django.utils import timezone
    from apps.hardware_requests.models import HardwareRequest
    from apps.makerspaces.models import MakerspaceMembership
    from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
    from tests.census.adapters.d07_models import local_row
    loan = local_row(HardwareRequest, world)
    with _write(world):
        HardwareRequest.objects.filter(pk=loan.pk).update(status=HardwareRequest.Status.ISSUED, return_due_at=timezone.now() + timedelta(days=3))
        policy, _ = MakerspaceLoanPolicy.objects.get_or_create(makerspace_id=world.space.pk)
        MakerspaceLoanPolicy.objects.filter(pk=policy.pk).update(loan_renewal_mode=MakerspaceLoanPolicy.RenewalMode.AUTO)
    borrower = loan.requester
    if not MakerspaceMembership.objects.filter(makerspace_id=world.space.pk, user=borrower, status="active").exists():
        from apps.makerspaces.membership_activation import _activate_membership
        from apps.makerspaces.models import MakerspaceRole
        role = MakerspaceRole.objects.get(makerspace_id=world.space.pk, slug="member")
        with _write(world):
            _activate_membership(world.actor, world.space, borrower, role, source="manual")
    return {"pk": loan.pk}


def out_of_stock(operation, world):
    """`member-loan-waitlist` POST refuses an item that is available now: the census product has none left."""
    if _short(operation) != "member-loan-waitlist" or operation.method != "POST":
        return {}
    from apps.inventory.models import InventoryProduct
    from tests.census.adapters.d07_models import local_row
    product = local_row(InventoryProduct, world)
    with _write(world):
        InventoryProduct.objects.filter(pk=product.pk).update(available_quantity=0)
    return {}


def public_images(monkeypatch):
    """The public-image bucket double (as `inv_lane_c_03_D07.environment` does for the sponsor logo): the object exists and is an image."""
    from types import SimpleNamespace
    from apps.inventory import public_image_storage as images
    monkeypatch.setattr(images, "presigned_upload", lambda key, content_type, **options: {"url": "https://storage.example.test/" + key, "fields": {}})
    monkeypatch.setattr(images, "finalize_upload", lambda key: SimpleNamespace(status="ok", size=123))
    monkeypatch.setattr(images, "sniff_is_valid_image", lambda key: True)
    # the rest of the swap (`profile_images._swap`, `set_project_image`) reads the object's size through the same client
    from tests.census import inv_lane_a_07_D07 as doubles
    bucket = doubles.MemoryBucket()
    doubles.CURRENT["bucket"] = bucket
    monkeypatch.setattr(images, "object_size", lambda key: bucket.objects.get(key) and len(bucket.objects[key]) or 1234)
    monkeypatch.setattr(images, "delete_object", lambda key: True)
    monkeypatch.setattr(images, "release_public_image_on_commit", lambda *args, **kwargs: None)
    monkeypatch.setattr(images, "_client", lambda: bucket)
    monkeypatch.setattr(images, "_public_client", lambda: bucket)


def rail(operation, world):
    """Online rail in TEST mode for the charge routes: the payments module and every domain switch on, Stripe credentials stored through the
    settings model (the vendor calls themselves are doubled by `inv_lane_e_09_D07.apply`)."""
    if operation.bare_name not in {"member-payment-checkout", "member-payment-mobile-intent"}:
        return {}
    from apps.payments.models import MakerspacePaymentSettings
    from tests.census.inv_lane_e_05_D07 import _switch
    _switch(world, modules=("payments", "member_accounts"), features=(
        "payments.enabled", "payments.membership", "payments.loans", "payments.machines", "payments.bookings", "payments.events",
        "payments.shop", "payments.donations", "charges.enabled"))
    row = MakerspacePaymentSettings.for_makerspace(world.space)
    row.provider = "stripe"
    row.stripe_publishable_key = "pk_test_d07"
    row.set_stripe_secret_key("sk_test_d07")
    row.set_stripe_webhook_secret("whsec_d07")
    row.save()
    return {}


BUILDERS = [kit, booking_website, renewable_loan, rail, out_of_stock]
FACTS = [upload_facts]
