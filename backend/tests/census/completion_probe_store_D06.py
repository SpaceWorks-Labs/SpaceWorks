"""Small in-memory S3 protocol for successful prerequisites of qualification faults.

Conditional writes are serialized. Version/retention and readback checks remain
real product code; this double only answers the external SDK operations.
"""
from io import BytesIO
from threading import Lock

from tests.census.completion_faults_D06 import unavailable


class ProbeStore:
    def __init__(self, injected, contract):
        self.injected, self.contract = injected, contract
        self.objects, self.uploads, self.lock = {}, {}, Lock()
        sdk = injected.sdk
        sdk.meta.endpoint_url = contract.identity.endpoint
        sdk.meta.region_name = contract.identity.region
        for method in ("put_object", "get_object", "head_object", "delete_object", "copy_object",
                       "create_multipart_upload", "upload_part", "complete_multipart_upload",
                       "abort_multipart_upload", "get_bucket_versioning", "list_object_versions"):
            injected.overrides[method] = getattr(self, method)
        sdk.get_object_lock_configuration.return_value = {"ObjectLockConfiguration": {"ObjectLockEnabled": "Enabled"}}
        sdk.get_object_retention.side_effect = self.retention

    def put_object(self, **kwargs):
        key = kwargs["Key"]
        with self.lock:
            if kwargs.get("IfNoneMatch") == "*" and key in self.objects:
                raise unavailable("PreconditionFailed", 412)
            body = kwargs.get("Body", b"")
            data = body.read() if hasattr(body, "read") else body
            self.objects[key] = {**kwargs, "data": data}
        return {"VersionId": "v1" if self.contract.versioning == "enabled" else "null", "ETag": "etag"}

    def get_object(self, **kwargs):
        data = self.objects.get(kwargs["Key"])
        if data is None:
            raise unavailable("NoSuchKey", 404)
        body = BytesIO(data["data"])
        self.injected.bodies.append(body)
        return {"Body": body, "ContentLength": len(data["data"]), "ContentType": data.get("ContentType", "image/png")}

    def head_object(self, **kwargs):
        value = self.objects.get(kwargs["Key"])
        if value is None:
            raise unavailable("NoSuchKey", 404)
        return {"ContentLength": len(value["data"]), "ETag": "etag"}

    def delete_object(self, **kwargs):
        value = self.objects.get(kwargs["Key"])
        if value and value.get("ObjectLockMode"):
            raise unavailable("AccessDenied", 403)
        self.objects.pop(kwargs["Key"], None)
        return {}

    def copy_object(self, **kwargs):
        self.objects[kwargs["Key"]] = dict(self.objects[kwargs["CopySource"]["Key"]])
        return {"CopyObjectResult": {"ETag": "etag"}}

    def create_multipart_upload(self, **kwargs):
        self.uploads[kwargs["Key"]] = []
        return {"UploadId": "upload"}

    def upload_part(self, **kwargs):
        self.uploads[kwargs["Key"]].append(kwargs["Body"])
        return {"ETag": "etag"}

    def complete_multipart_upload(self, **kwargs):
        self.objects[kwargs["Key"]] = {"data": b"".join(self.uploads.pop(kwargs["Key"]))}
        return {}

    def abort_multipart_upload(self, **kwargs):
        self.uploads.pop(kwargs["Key"], None)
        return {}

    def get_bucket_versioning(self, **kwargs):
        return {"Status": "Enabled"} if self.contract.versioning == "enabled" else {}

    def list_object_versions(self, **kwargs):
        return {}

    def retention(self, **kwargs):
        value = self.objects[kwargs["Key"]]
        return {"Retention": {"Mode": value["ObjectLockMode"], "RetainUntilDate": value["ObjectLockRetainUntilDate"]}}
