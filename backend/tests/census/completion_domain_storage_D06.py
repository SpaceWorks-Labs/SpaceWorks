"""Domain storage entry points retain real validation, quota and ownership checks."""
from importlib import import_module
from io import BytesIO
from types import SimpleNamespace as NS

from apps.evidence import storage as evidence
from apps.inventory import public_image_storage as public
from tests.census.completion_artifact_storage_D06 import png_bytes
from tests.census.completion_faults_D06 import unavailable

OWNERS = {
    "apps/bookings/services_images.py": ("cleanup_unattached_space_image",),
    "apps/events/programme/cover_finalize.py": ("convert_to_webp",),
    "apps/inventory/public_image_cloud.py": ("_finalize",),
    "apps/inventory/public_image_promotion.py": ("_snapshot", "_discard_staging", "finalize"),
    "apps/machines/job_files.py": ("_reader",),
    "apps/makerspaces/event_asset_work.py": ("perform",),
    "apps/makerspaces/resource_clone.py": ("AssetCopies.cleanup", "AssetCopies.copy_image"),
    "apps/operations/management/commands/_showcase_evidence.py": ("upload_evidence",),
}


def prepare(site, injected, world, monkeypatch, settings, *, cleanup_path="existing"):
    module = import_module(site.module)
    sdk = injected.sdk
    key = public.build_object_key("event", world.space.pk, ".png")
    monkeypatch.setattr(public, "_client", lambda: sdk)
    monkeypatch.setattr(evidence, "_client", lambda: sdk)
    injected.data = png_bytes()
    injected.overrides["get_object"] = _object_reader(injected, key)
    settings.SPACEWORKS_DEPLOYMENT_MODE, settings.SPACEWORKS_DEPLOYMENT_PROFILE = "host", "full"
    settings.STORAGE_CAPABILITIES_FILE = ""
    settings.STORAGE_PRESIGN_METHOD = "post"
    expected, value = evidence.StorageUnavailable, None
    checks = lambda: None
    if site.owner == "cleanup_unattached_space_image":
        from apps.bookings import storage as booking_storage
        from apps.bookings.models import BookableSpace
        row = BookableSpace.objects.create(makerspace=world.space, name="Census room",
            image_key=key if site.ordinal == 2 else "")
        # The observed call is a storage port, whose first remote operation is
        # the history listing. Keep the actual delete wrapper and its logging.
        injected.selected_method = "list_object_versions"
        expected = None
        call = lambda: module.cleanup_unattached_space_image(row, object_key=key, storage=booking_storage)
    elif site.owner == "convert_to_webp":
        call = lambda: module.convert_to_webp(key)
    elif site.path.endswith("public_image_cloud.py"):
        injected.overrides["get_object"] = _object_reader(injected, key, absent=True)
        call = lambda: module.finalize(public, key)
    elif site.path.endswith("public_image_promotion.py"):
        owner = site.owner
        if owner == "_snapshot":
            call = lambda: module.finalize(public, key)
        elif site.callee.endswith("put_object"):
            injected.overrides["get_object"] = _object_reader(injected, key, first_absent=True)
            call = lambda: module.finalize(public, key)
        else:
            injected.selected_method = "list_object_versions"
            expected = None
            status = "invalid_image" if cleanup_path == "invalid" else "ok"
            if cleanup_path == "existing":
                def missing_stage(**kwargs):
                    assert (kwargs["Bucket"], kwargs["Key"]) == (
                        settings.AWS_STORAGE_BUCKET_NAME, "staging/public-images/" + key)
                    raise unavailable("NoSuchKey", 404)

                # The private candidate is already absent. Its real absence proof
                # must finish before the legacy public candidate hits the fault.
                injected.overrides["list_object_versions"] = lambda **kwargs: {
                    "Versions": [], "DeleteMarkers": [], "IsTruncated": False,
                }
                injected.overrides["head_object"] = missing_stage
            else:
                injected.overrides["get_object"] = _object_reader(
                    injected, key, first_absent=True, legacy_stage=True, invalid_stage=cleanup_path == "invalid")
            value = (status, 8 if status == "invalid_image" else len(injected.data))
            call = lambda: module.finalize(public, key)

            def checks():
                assert sdk.put_object.call_count == (1 if cleanup_path == "promoted" else 0)
    elif site.owner == "_reader":
        from apps.machines import service_storage
        monkeypatch.setattr(service_storage, "_client", lambda: sdk)
        call = lambda: module._reader(NS(object_key=key), 4)
    elif site.owner == "perform":
        if site.callee.endswith("copy_object"):
            original_head = injected._method("head_object")
            def head(**kwargs):
                if kwargs["Key"] == key:
                    raise unavailable("NoSuchKey", 404)
                return original_head(**kwargs)
            sdk.head_object.side_effect = head
            plan = {"storage": public, "key": key, "size": len(injected.data), "source": "staging/" + key, "ready": False}
        else:
            from apps.makerspaces import website_assets
            injected.selected_method = "list_object_versions"
            plan = {"storage": website_assets, "key": key, "size": len(injected.data),
                    "data": injected.data, "converted": injected.data, "ready": False}
        call = lambda: module.perform(plan)
        def checks():
            assert plan["ready"] is False
    elif site.owner == "AssetCopies.copy_image":
        copies = module.AssetCopies()
        image = module.OwnedImage(source_key="staging/" + key, source_prefix="staging/",
            destination_prefix=f"event/{world.space.pk}/", max_bytes=1024)
        call = lambda: copies.prepare_image(world.space, image, storage=public)
        def checks():
            assert len(copies.created) == 1
            assert copies.committed is False
    elif site.owner == "AssetCopies.cleanup":
        copies = module.AssetCopies()
        copies.created = [(public, key)]
        injected.selected_method = "list_object_versions"
        expected = None
        call = copies.cleanup
    else:
        settings.STORAGE_PRESIGN_METHOD = "post"
        signing = NS(meta=NS(endpoint_url="https://provider.invalid"),
            generate_presigned_post=lambda **kw: {
                "url": "https://provider.invalid/upload", "fields": {"key": kw["Key"]}})
        monkeypatch.setattr(evidence, "_public_client", lambda: signing)
        expected = type(injected.error)  # CLI failure is propagated to the command.
        call = lambda: module.upload_evidence(world.space, world.actor, "issue", "Census tool")
    return call, expected, value, checks


def _object_reader(injected, final_key, *, absent=False, first_absent=False, invalid_stage=False, legacy_stage=False):
    count = [0]
    def read(**kwargs):
        count[0] += 1
        if ((absent and kwargs["Key"] == final_key) or (first_absent and count[0] == 1)
                or (legacy_stage and kwargs["Key"] not in {final_key, "staging/" + final_key})):
            raise unavailable("NoSuchKey", 404)
        data = b"notimage" if invalid_stage else injected.data
        body = BytesIO(data)
        injected.bodies.append(body)
        return {"Body": body, "ContentLength": len(data), "ContentType": "image/png", "VersionId": "v1"}
    return read
