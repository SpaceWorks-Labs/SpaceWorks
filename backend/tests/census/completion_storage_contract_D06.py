"""Install a real parsed capability file and matching durable verification rows."""
import json

from django.utils import timezone

from apps.operations.models import StorageCapabilityState
from apps.storage_capabilities.configuration import read_configuration
from tests.cloud.storage.test_contracts import configuration


def install(tmp_path, settings, sdk, *, versioned=False):
    document = configuration()
    if versioned:
        for value in document["buckets"].values():
            value.update(versioning="enabled", list_delete_versions=True)
    path = tmp_path / "capabilities.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    settings.STORAGE_CAPABILITIES_FILE = str(path)
    settings.AWS_STORAGE_BUCKET_NAME, settings.PUBLIC_IMAGE_BUCKET = "private", "images"
    settings.SPACEWORKS_DEPLOYMENT_MODE, settings.SPACEWORKS_DEPLOYMENT_PROFILE = "host", "full"
    sdk.meta.endpoint_url, sdk.meta.region_name = "https://s3.example.test", "auto"
    contracts = read_configuration(path)
    for role, value in contracts.items():
        StorageCapabilityState.objects.create(identity_fingerprint=value.identity.fingerprint,
            logical_role=role, generation=value.generation, configuration_fingerprint=value.fingerprint,
            history_possible=versioned, verified_at=timezone.now(),
            identity={"endpoint": value.identity.endpoint, "region": value.identity.region, "bucket": value.identity.bucket},
            facts={"conditional_create": True, "copy": True})
    return contracts
