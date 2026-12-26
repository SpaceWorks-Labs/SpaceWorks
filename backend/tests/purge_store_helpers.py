"""A stand-in for the storage client of the purge clean-ups: it only knows which (bucket, key) pairs have bytes."""
from botocore.exceptions import ClientError


class StoreClient:
    def __init__(self, files=()):
        self.files = files

    def head_object(self, *, Bucket, Key):
        if (Bucket, Key) not in self.files:
            raise ClientError({"Error": {"Code": "404"}, "ResponseMetadata": {"HTTPStatusCode": 404}}, "HeadObject")
        return {}

    def close(self):
        pass
