"""Fixture-scoped external-service doubles for the lane A/E built-state probes (CEN-AE). Importing this module never touches the DB.

The request is sent AFTER the builders return, so a patch made inside a builder cannot span it: `environment` is called by the probe
test (`monkeypatch` is function scoped and undone with the test). The double replaces `apps.evidence.storage._client` (the one boto
client every private-bucket helper goes through) with an in-memory bucket, so no DNS lookup or network call is made.
"""
from io import BytesIO

CURRENT = {}  # the in-memory bucket of the running test (set by `environment`; builders read it through `stage`)
STORAGE_APPS = frozenset({"card_designs"})
STORAGE_ROUTES = frozenset({"public-booking-website-image", "member-card-photo", "member-card-photo-from-profile", "member-profile-image", "member-admission-photo",
                            "member-admission-file-presign", "member-admission-file-complete", "member-admission-file",
                            "member-admission-file-link", "member-account-renewal-photo", "makerspace-public-page-asset", "makerspace-public-page-assets",
                            "organization-public-page-asset", "organization-public-page-assets"})


class MemoryBucket:
    """The subset of the boto3 S3 client the private-bucket helpers call; everything else answers an empty success."""

    def __init__(self):
        self.objects = {}

    def put_object(self, *, Bucket, Key, Body, ContentType="application/octet-stream", **_):
        self.objects[Key] = bytes(Body)
        return {}

    def get_object(self, *, Bucket, Key, **_):
        if Key not in self.objects:
            from botocore.exceptions import ClientError
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": BytesIO(self.objects[Key]), "ContentLength": len(self.objects[Key])}

    def head_object(self, *, Bucket, Key, **_):
        if Key not in self.objects:
            from botocore.exceptions import ClientError
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {"ContentLength": len(self.objects[Key]), "ContentType": "image/png", "ETag": '"d07-' + str(len(self.objects[Key])) + '"'}

    def copy_object(self, *, Bucket, Key, CopySource, **_):
        self.objects[Key] = self.objects.get(CopySource["Key"], b"")
        return {}

    def delete_object(self, *, Bucket, Key, **_):
        self.objects.pop(Key, None)
        return {}

    def list_object_versions(self, **_):
        return {"Versions": [], "DeleteMarkers": [], "IsTruncated": False}

    def generate_presigned_url(self, op, Params=None, **_):
        return "https://storage.example.test/" + str((Params or {}).get("Key", ""))

    def generate_presigned_post(self, Bucket, Key, **_):
        return {"url": "https://storage.example.test/" + Key, "fields": {}}

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *args, **kwargs: {}


def needs_storage(operation):
    from tests.census.inv_open_sets_D07 import app_of
    return app_of(operation) in STORAGE_APPS or operation.name.split(":")[-1] in STORAGE_ROUTES


def environment(operation, monkeypatch):
    if needs_storage(operation):
        bucket = MemoryBucket()
        CURRENT["bucket"] = bucket  # builders and request facts of the same test stage uploads into it (`stage`)
        monkeypatch.setattr("apps.evidence.storage._client", lambda: bucket)
        # `delete_object_strict` first proves the bucket's versioning contract (`object_storage.deletion_contract`), which an in-memory
        # client cannot answer: the strict delete is doubled at the same boundary (every version of a key is the one entry).
        monkeypatch.setattr("apps.evidence.storage.delete_object_strict", lambda key, **_: (
            "deleted" if bucket.objects.pop(key, None) is not None else "absent_or_version_only"))


def stage(key, data):
    """Put `data` at the STAGING key of `key` (what a browser upload to the presigned URL would have done)."""
    from apps.evidence.storage import staging_key
    CURRENT["bucket"].objects[staging_key(key)] = bytes(data)


def png():
    from PIL import Image
    out = BytesIO()
    Image.new("RGB", (32, 32), (20, 120, 200)).save(out, format="PNG")
    return out.getvalue()
