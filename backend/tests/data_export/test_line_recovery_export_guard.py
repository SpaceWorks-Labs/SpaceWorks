import pytest

from apps.data_export.datasets import DATASETS
from apps.data_export.fields import FIELDS
from apps.data_export.guards import RegistryError, validate_readable_pii
from apps.data_export.types import Emitted, Fidelity


def test_required_encrypted_fields_in_readable_datasets_must_be_omitted():
    readable_models = {dataset.model for dataset in DATASETS.values() if dataset.fidelity is Fidelity.REDACTED}
    validate_readable_pii(readable_models, FIELDS)

    fields = {**FIELDS, (Fidelity.REDACTED, "payments.DonorTaxDetail", "pan"): Emitted()}
    with pytest.raises(RegistryError, match=r"REDACTED must omit encryption-required PII: payments\.DonorTaxDetail\.pan"):
        validate_readable_pii(readable_models, fields)
