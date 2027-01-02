"""A stand-in for the storage client of the purge clean-ups: it knows which (bucket, key) pairs have bytes, and old versions."""
from botocore.exceptions import ClientError


class StoreClient:
    def __init__(self, files=(), old_versions=()):
        self.files, self.old_versions = files, old_versions

    def head_object(self, *, Bucket, Key):
        if (Bucket, Key) not in self.files:
            raise ClientError({"Error": {"Code": "404"}, "ResponseMetadata": {"HTTPStatusCode": 404}}, "HeadObject")
        return {}

    def list_object_versions(self, *, Bucket, Prefix, **_params):
        found = [key for bucket, key in {*self.files, *self.old_versions} if bucket == Bucket and key.startswith(Prefix)]
        return {"Versions": [{"Key": key, "VersionId": "1"} for key in found]}

    def close(self):
        pass
