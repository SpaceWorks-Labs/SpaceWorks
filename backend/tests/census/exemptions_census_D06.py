"""Only concrete non-network and protocol-body exceptions are admitted."""
EXEMPTIONS = {
    'apps/accounts/profile_photo_sweep.py:sweep_staged_profile_uploads:apps.evidence.storage._client().get_paginator#1': 'Constructs a local paginator; its paginate network call remains an independent obligation.',
    'apps/accounts/saved_details/storage.py:initialize:client().generate_presigned_post#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/card_designs/storage.py:signed_url:apps.evidence.storage._public_client().generate_presigned_url#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/data_export/storage.py:signed_archive_url:_client().generate_presigned_url#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/events/certificate_artwork_storage.py:upload_url:signer.generate_presigned_url#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/events/certificate_storage.py:presigned_download:_client().generate_presigned_url#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/events/staged_forms/storage.py:StageStorage.initialize:self.browser_client.generate_presigned_post#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/events/submissions/storage.py:EventAssetStorage.initialize:self.browser_client.generate_presigned_post#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/events/submissions/storage.py:EventAssetStorage.sign_parts:self.browser_client.generate_presigned_url#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/events/submissions/storage_cleanup.py:delete_keys:storage.client.get_paginator#1': 'Constructs a local paginator; its paginate network calls remain independent obligations.',
    'apps/events/submissions/storage_cleanup.py:delete_keys:storage.client.get_paginator#2': 'Constructs a local paginator; its paginate network calls remain independent obligations.',
    'apps/evidence/storage.py:presigned_get_url:_public_client().generate_presigned_url#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/makerspaces/application_files_serve.py:signed_link:apps.evidence.storage._public_client().generate_presigned_url#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/machines/service_storage.py:presigned_download_url:_public_client().generate_presigned_url#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/machines/service_storage.py:presigned_get_url:_public_client().generate_presigned_url#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/machines/storage.py:presigned_get_url:_public_client().generate_presigned_url#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/maintenance/storage.py:presigned_get_url:_public_client().generate_presigned_url#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/operations/report_delivery_storage.py:signed_download_url:apps.evidence.storage._public_client().generate_presigned_url#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    "apps/payments/event_payouts/attachment_storage.py:FinanceStorage.initialize:bool_or(self.browser,client()).generate_presigned_post#1": 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/payments/admin.py:_release_closed_pages:model_admin.get_object#1': "A database read through Django's ModelAdmin.get_object; this function's provider call is closed_sessions.release.",
    'apps/procurement/storage.py:presigned_get_url:_public_client().generate_presigned_url#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/storage_capabilities/delivery_probes.py:probe_delivery:signing_client.generate_presigned_post#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/storage_capabilities/delivery_probes.py:probe_delivery:signing_client.generate_presigned_url#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/storage_capabilities/delivery_probes.py:probe_delivery:signing_client.generate_presigned_url#2': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/storage_capabilities/presigning.py:_sign:signing_client.generate_presigned_post#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/storage_capabilities/presigning.py:_sign:signing_client.generate_presigned_url#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/storage_capabilities/upload_probes.py:probe_upload_methods:client.generate_presigned_post#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    'apps/storage_capabilities/upload_probes.py:probe_upload_methods:client.generate_presigned_url#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
    # 1290 sweep: record why this scoped lookup needs no outbound adapter; backend/apps/tenant_migration/locked_request.py:63
    'apps/tenant_migration/locked_request.py:_check_target_authority:view.get_object#1': "Runs the view's scoped ORM lookup and object permission on the already-refused write path; a database fault returns 500 without mutation.",
    'apps/warranty/storage.py:presigned_get_url:_public_client().generate_presigned_url#1': 'Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site.',
}

FAULT_EXEMPTIONS = {
    ('apps/integrations/mail_providers/sendgrid.py:EmailBackend.send_messages:requests.Session().post#1', 'malformed'): 'SendGrid acceptance is HTTP 202 with an optional message-id header; no JSON response body contract.',
    ('apps/integrations/webhooks.py:_post_to_target:_PinnedHTTPSConnection().request#1', 'malformed'): "Room webhook acceptance is status-only; Slack may reply plain 'ok', Discord may reply no body.",
}
