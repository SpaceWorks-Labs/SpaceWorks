"""Source-gate declarations for handlers only the routed check sees: inherited, factory-built or plain views."""

_RESTORE = "Global account state; restoring an account gives back no tenant row or authority."

ROUTED_ANONYMOUS_EXEMPTIONS = {
    **{
        f"apps.accounts.views_account_restore.AccountRestore{name}View.post": _RESTORE
        for name in ("Email", "Phone", "SocialStart", "SocialComplete")
    },
    "apps.accounts.views_mfa.MFAVerifyView.post": "Global MFA challenge and session state (the confirm route too).",
    "apps.accounts.views_refresh.RefreshView.post": "Global session rotation state.",
    "apps.card_designs.wallet.views_apple.ApplePassLogView.post": "Accepts and drops a device log; nothing is written.",
}

ROUTED_ANONYMOUS_PARTICIPANTS = {
    "apps.card_designs.wallet.views_apple.ApplePassRegistrationView.post": "devices.register_device takes tenant_write.",
    "apps.card_designs.wallet.views_apple.ApplePassRegistrationView.delete": "devices.unregister_device takes tenant_write.",
    "apps.events.views_checkin_station.EventStationSyncView.post": "synchronize writes inside the event write boundary.",
    "apps.events.views_station_badges.EventStationBadgeReceiptsView.post": "record_receipts is an event_write.",
}

# Routed only when OpenID Connect has a signing key, so never reported stale.
OPTIONAL_PLAIN_VIEWS = {
    "oauth2_provider.views.oidc.ConnectDiscoveryInfoView": "Read-only OpenID discovery document.",
    "oauth2_provider.views.oidc.JwksInfoView": "Read-only public signing keys.",
}

# Plain Django views have no DRF authentication, so no late gate: each says why it needs none.
HTTP_PLAIN_VIEWS = {
    "apps.accounts.control_mfa.control_mfa": "The platform operator's own second factor and session.",
    "apps.accounts.reauthentication_control.control_reauthentication": "The platform operator's own session.",
    "apps.accounts.control_password.password_change": "The account's own password, sessions and devices; no tenant row.",
    "apps.operations.control_storage.control_storage": "Read-only (require_safe).",
    "apps.tenant_rls.control.control_rls": "Read-only (require_safe).",
    "config.urls.docs_root": "Redirects to the API documentation; writes nothing.",
    "apps.apiclients.urls_tokens._protocol_view.<locals>.throttled": (
        "The OAuth protocol views (token, revoke, introspect, userinfo): global token rows only, no tenant row."
    ),
    "apps.apiclients.urls_tokens.authorize_redirect": "Redirects to the console consent screen; writes nothing.",
}
