"""Shared values for restoring exported records."""

# Restored download jobs may never retain a source deployment bearer.
CLEARED_DOWNLOAD_BEARER = {'download_token_digest': '', 'download_token_expires_at': None, 'download_token_consumed_at': None, 'download_issued_to': None}
