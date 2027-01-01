#!/usr/bin/env python3
"""Read-only proof that missing legacy key material is unused, never guessed."""
import os
import sys


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django
    django.setup()
    from apps.encryption.models import MakerspaceEncryptionKey, SearchKeyGeneration
    try:
        from apps.encryption.account_models import AccountPiiKey
    except ImportError:  # a release from before Saved details, run by its updater
        AccountPiiKey = None
    keys = MakerspaceEncryptionKey.objects
    # 0: a local master key is in use, 2: only AWS KMS is, 1: no space has a key.
    master_use = 0 if keys.exclude(broker_backend="aws_kms").exists() else 2 if keys.exists() else 1
    search_unused = not SearchKeyGeneration.objects.exists()
    account_off_kms = AccountPiiKey is None or not AccountPiiKey.objects.filter(broker_backend="aws_kms").exists()
    print(f"{master_use}|{int(search_unused)}|{int(account_off_kms)}")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("Cannot prove unused legacy encryption keys; recover the original keys before proceeding.")
