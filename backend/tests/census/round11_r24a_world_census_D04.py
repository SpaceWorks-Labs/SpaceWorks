"""Round 24A shared worlds (decision 760 rules): the saved-details owner and its persisted rows.

* ``sd_owner(patch)``        the ``tests/accounts/saved_details/conftest.owner`` fixture without pytest fixtures: saved details on, local key broker, a fresh Fernet master key, the contract field provider
* ``sd_intent(owner, patch)``  ``(pk, result)`` a PENDING saved-detail update intent inserted through the real ``prepare`` + ``insert_prepared_locked`` (what the tests' ``prepared`` / ``insert`` do)
* ``sd_asset(owner, patch, **cols)``  a persisted ``MemberSavedAsset`` (initialisation is stubbed: storage presigning is outside the clock rules under test)
"""
from datetime import timedelta
from uuid import uuid4

from cryptography.fernet import Fernet
from django.conf import settings
from django.utils import timezone


def sd_owner(patch):
    from apps.accounts.models import User
    from apps.accounts.saved_details import fields
    from tests.accounts.saved_details.conftest import ContractFields
    for name, value in (("ACCOUNT_SAVED_DETAILS_ENABLED", True), ("ACCOUNT_PII_KEY_BROKER", "local"), ("ACCOUNT_PII_MASTER_KEY", Fernet.generate_key().decode()),
                        ("ACCOUNT_PII_MASTER_KEY_PREVIOUS", ""), ("PII_ENCRYPTION_ENABLED", False)):
        patch.setattr(settings, name, value, raising=False)
    patch.setattr(fields, "_provider", ContractFields())
    return User.objects.create_user(username=f"vault-{uuid4().hex}")


def sd_intent(owner, patch):
    from tests.accounts.saved_details.test_intents import insert, prepared
    subject, form, result = prepared(owner)
    return insert(owner, subject, form, result, patch), result


def sd_asset(owner, patch, **columns):
    from apps.accounts.saved_details import assets, storage
    from apps.accounts.saved_details.models import MemberSavedAsset
    from apps.makerspaces.private_upload_transport import UploadDescriptor
    patch.setattr(storage, "initialize", lambda asset: UploadDescriptor(
        method="POST", url="https://storage.example/upload", fields={"key": asset.staging_key},
        expires_at=timezone.now() + timedelta(minutes=10), generation=asset.generation))
    result = assets.create_resume(owner.pk, {"filename": "resume.pdf", "mime": "application/pdf", "bytes": 10}, uuid4())
    MemberSavedAsset.objects.filter(pk=result["asset_id"]).update(**columns)
    return MemberSavedAsset.objects.get(pk=result["asset_id"])
