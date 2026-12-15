"""Invocation recipes for bounded PDFs, artwork, account archives and logos."""
from hashlib import sha256
from importlib import import_module
from io import BytesIO
from types import SimpleNamespace as NS

from apps.evidence import storage as evidence
from apps.makerspaces.private_upload_transport import PrivateTransportError
from tests.census.completion_event_storage_D06 import streamed
from tests.census.completion_faults_D06 import unavailable

OWNERS = {
    "apps/accounts/saved_details/storage.py": ("put_archive", "read_range", "verify_resume"),
    "apps/events/certificate_artwork_storage.py": ("_read", "promote_bytes"),
    "apps/events/certificate_storage.py": ("_digest_or_none", "store_immutable_pdf"),
    "apps/events/profile_photos/snapshot.py": ("read_public_png",),
    "apps/events/programme/cover_finalize.py": ("_read",),
    # 1290 sweep: track the SDK call reached through read_public_image; backend/apps/card_designs/images.py:57,66
    "apps/card_designs/images.py": ("_read_public_image",),
    "apps/makerspaces/member_card_storage.py": ("_read_photo",),
    "apps/makerspaces/website_assets.py": ("_put",),
    "apps/makerspaces/website_serving.py": ("private_image_response",),
    "apps/operations/report_delivery_storage.py": ("store_report_object", "store_report_stream", "open_report_stream"),
    "apps/payments/document_pdf_assets.py": ("_read", "retain_logo"),
    "apps/tenant_migration/object_storage.py": ("list_staging_keys",),
    "apps/private_uploads.py": ("_finalize", "_legacy_promote"),
}


def png_bytes():
    from PIL import Image
    output = BytesIO()
    Image.new("RGB", (2, 2), "white").save(output, format="PNG")
    return output.getvalue()


def prepare(site, fault, monkeypatch, settings):
    module = import_module(site.module)
    key, sdk = "events/1/assets/census.pdf", fault.sdk
    expected, code, status, value = evidence.StorageUnavailable, None, None, None
    monkeypatch.setattr(evidence, "_client", lambda *a, **kw: sdk)
    if site.path.endswith("saved_details/storage.py"):
        from apps.accounts.saved_details.errors import SavedDetailsError
        monkeypatch.setattr(module, "client", lambda **kw: sdk)
        settings.ACCOUNT_SAVED_RESUME_SCAN_REQUIRED = False
        expected, code, status = SavedDetailsError, "storage_unavailable", 503
        if site.owner == "verify_resume":
            from pypdf import PdfWriter
            output = BytesIO()
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer.write(output)
            fault.data = output.getvalue()
            asset = NS(staging_key="staging/" + key, verification_key="verification/" + key,
                       object_key=key, size_bytes=len(fault.data))
            call = lambda: module.verify_resume(asset)
        elif site.owner == "put_archive":
            call = lambda: module.put_archive(key, b"archive")
        else:
            expected = PrivateTransportError
            call = lambda: streamed(module.read_range)
    elif site.path.endswith("certificate_artwork_storage.py"):
        expected, code, status = module.ArtworkUnavailable, "artwork_storage_unavailable", 503
        monkeypatch.setattr(module, "_client", lambda *a: sdk)
        if site.owner == "_read":
            if site.ordinal == 2:
                count = iter([unavailable("NoSuchVersion", 404)])
                fault.overrides["get_object"] = lambda **kw: (_ for _ in ()).throw(next(count))
            call = lambda: module.read_artwork(key, "v1", "digest")
        else:
            fault.data = png_bytes()
            fault.overrides["get_object"] = _get_png(fault)
            call = lambda: module.promote_bytes(NS(object_key=key))
    elif site.path.endswith("certificate_storage.py"):
        monkeypatch.setattr(module, "_client", lambda *a: sdk)
        expected = module.CertificateStorageUnavailable
        if site.owner == "store_immutable_pdf":
            fault.overrides["get_object"] = lambda **kw: (_ for _ in ()).throw(unavailable("NoSuchKey", 404))
        call = lambda: module.store_immutable_pdf(key, b"test")
    elif site.path.endswith("profile_photos/snapshot.py"):
        from apps.events import certificate_storage
        monkeypatch.setattr(certificate_storage, "_client", lambda *a: sdk)
        expected, code, status = module.PhotoUnavailable, "photo_unavailable", 503
        call = lambda: module.read_public_png(key)
    elif site.path.endswith("cover_finalize.py"):
        monkeypatch.setattr(module.public_image_storage, "_client", lambda: sdk)
        call = lambda: module._read(key)
    elif site.path.endswith("card_designs/images.py"):
        monkeypatch.setattr(evidence, "_s3_client", lambda *a: sdk)
        expected = None
        call = lambda: module.read_public_image(key)
    elif site.owner == "_read_photo":  # `photo_bytes` now withholds a pending photo first, then reads through this
        expected = None
        call = lambda: module._read_photo(key)
    elif site.owner == "_put":
        call = lambda: module._put(key, b"test", "image/webp")
    elif site.owner == "private_image_response":
        expected = None
        value = "http_503"
        call = lambda: module.private_image_response(key)
    elif site.owner == "store_report_object":
        call = lambda: module.store_report_object(key, b"report", "csv")
    elif site.owner == "store_report_stream":
        def call():
            with BytesIO(b"report") as stream:
                module.store_report_stream(key, stream, "csv")
    elif site.owner == "open_report_stream":
        call = lambda: module.open_report_stream(key)
    elif site.path.endswith("document_pdf_assets.py"):
        monkeypatch.setattr(module, "_client", lambda: sdk)
        expected = None
        fault.data = png_bytes()
        call = lambda: module.retain_logo(NS(pk=1, logo_key=key))
        value = ("", "")
    elif site.owner == "list_staging_keys":
        monkeypatch.setattr(module, "client", lambda: sdk)
        expected = module.TenantObjectStorageError
        call = lambda: module.list_staging_keys("census")
    else:
        # Use the real evidence storage object; the preliminary final-key HEAD
        # is genuinely absent, rather than bypassing the final locator check.
        original_head = fault._method("head_object")
        def head(**kwargs):
            if kwargs["Key"] == key:
                raise unavailable("NoSuchKey", 404)
            return original_head(**kwargs)
        sdk.head_object.side_effect = head
        settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
        if site.owner == "_finalize":
            call = lambda: module.finalize(evidence, key, 1024)
        else:
            call = lambda: module.legacy_promote(evidence, "staging/" + key, key, 1024)
    return call, expected, code, status, value


def _get_png(fault):
    def read(**kwargs):
        body = BytesIO(fault.data)
        fault.bodies.append(body)
        return {"Body": body, "VersionId": "v1", "ContentLength": len(fault.data), "ContentType": "image/png"}
    return read
