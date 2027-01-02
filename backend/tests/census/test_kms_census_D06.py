"""Both account and tenant brokers refuse every SDK fault without returning a DEK."""
from unittest.mock import Mock

import pytest
from django.core.exceptions import ImproperlyConfigured

from apps.encryption.account_readiness import AccountKmsBroker, SavedDetailsUnavailable
from apps.encryption.brokers.aws_kms import AwsKmsBroker
from tests.census.cases_census_D06 import site_id, sites_for
from tests.census.faults_census_D06 import FAULTS, sdk_fault

pytestmark = pytest.mark.area_tenancy


@pytest.mark.parametrize("site", sites_for("kms"), ids=site_id)
@pytest.mark.parametrize("fault", FAULTS)
def test_broker_failure_never_returns_key_material(site, fault, monkeypatch, settings):
    settings.PII_AWS_KMS_KEY_ID = "tenant-key"
    settings.ACCOUNT_PII_AWS_KMS_KEY_ID = "account-key"
    account = site.owner.startswith("AccountKmsBroker.")
    broker = AccountKmsBroker() if account else AwsKmsBroker()
    sdk = Mock()
    selected = sdk_fault(sdk, site.callee.rsplit(".", 1)[-1], fault)
    monkeypatch.setattr(broker, "_client", lambda: sdk)
    owner = site.owner.split(".")[-1]
    arguments = (11, 2) if owner == "create_dek" else (b"x" * 32, 11, 2)
    expected = SavedDetailsUnavailable if account else ImproperlyConfigured
    with pytest.raises(expected) as caught:
        getattr(broker, owner)(*arguments)
    selected.assert_called_once()
    assert type(caught.value) is expected
    if account:
        assert (caught.value.status_code, caught.value.code) == (503, "saved_details_unavailable")
    else:
        assert str(caught.value) == "AWS KMS PII broker is unavailable."
    context = selected.call_args.kwargs["EncryptionContext"]
    assert context == ({"application": "spaceworks-account-pii-v1", "account_id": "11", "dek_version": "2"}
                       if account else {"application": "inventory-manager-pii", "makerspace_id": "11", "dek_version": "2"})
