"""R8 lane A shard 03: accounts sign-in / self-service routes (`self`), space packs GET, staff loan renewal.

* `self` (kind added in round 7, decision 724): the route acts on the caller's own sign-in or own account; every role
  (including the no-action `member`) is admitted and the handler must record no action gate. Every class below was read:
  its authority is `AllowAny` (sign-in, device attestation / refresh, password reset, sign-up, social / GitHub / OIDC /
  phone sign-in, claim-code redemption, social nonce) or `IsAuthenticated` over the caller's own row (social provider list /
  link / unlink, phone link / unlink, email-verification resend / confirm, link-start / link-callback) with no
  `rbac` / `require_action` / `can()` anywhere in the class. They sit in the staff matrix only because the route catalogue
  (`delegated_route_catalog`, `claim_routes_auth`) classifies the names; a claim session or restricted account is refused by
  the surface policy (a transport rule), not by a role. NOT `self`: `StaffMfaResetView` (actor-vs-target rule with the
  `mfa_reset_not_allowed` code, not expressible as a role verdict) and `PiiAccessView` (superadmin-only without an
  IsActiveSuperAdmin class).
* `SpacePackView.get`: `authorized_space` = `gate_local_action(MANAGE_MAKERSPACE)` (403 with standing) then the scoped
  lookup, the same two clauses the derived POST row carries.
* `StaffLoanRenewView.post`: product fix (fresh review) - the staff renewal answered a flat 404 to staff with standing but
  without ACCEPT_REQUEST; it now goes through `gate_local_action(ACCEPT_REQUEST, before=module guard)` (593(1)/733; a
  browser member stays 404). The row is that gate plus the ACCEPT_REQUEST-scoped request lookup.
"""
_SELF = (("self", ()),)
_A = "apps.accounts."

ROWS = (
    (_A + "views_claim", "ClaimRedemptionView", "POST", _SELF),
    (_A + "views_device", "DeviceAttestationChallengeView", "POST", _SELF),
    (_A + "views_device", "DeviceLoginView", "POST", _SELF),
    (_A + "views_device", "DeviceRefreshView", "POST", _SELF),
    (_A + "views_device_passkey", "DevicePasskeyLoginView", "POST", _SELF),
    (_A + "views_device_passkey", "DevicePasskeyOptionsView", "POST", _SELF),
    (_A + "views_github", "GithubBrowserCallbackView", "POST", _SELF),
    (_A + "views_github", "GithubBrowserStartView", "POST", _SELF),
    (_A + "views_github_native", "GithubNativeLoginView", "POST", _SELF),
    (_A + "views_github_native", "GithubNativeStartView", "POST", _SELF),
    (_A + "views_login", "LoginView", "POST", _SELF),
    (_A + "views_oidc_browser", "OidcBrowserCallbackView", "POST", _SELF),
    (_A + "views_oidc_browser", "OidcBrowserStartView", "POST", _SELF),
    (_A + "views_password", "ForgotPasswordView", "POST", _SELF),
    (_A + "views_password", "ResetPasswordConfirmView", "POST", _SELF),
    (_A + "views_phone", "PhoneLinkConfirmView", "POST", _SELF),
    (_A + "views_phone", "PhoneLinkStartView", "POST", _SELF),
    (_A + "views_phone", "PhoneLoginConfirmView", "POST", _SELF),
    (_A + "views_phone", "PhoneLoginStartView", "POST", _SELF),
    (_A + "views_phone", "PhoneUnlinkView", "DELETE", _SELF),
    (_A + "views_registration", "EmailVerificationConfirmView", "POST", _SELF),
    (_A + "views_registration", "EmailVerificationResendView", "POST", _SELF),
    (_A + "views_registration", "MemberSignUpView", "POST", _SELF),
    (_A + "views_social_identities", "SocialProviderDetailView", "DELETE", _SELF),
    (_A + "views_social_identities", "SocialProviderListLinkView", "GET POST", _SELF),
    (_A + "views_social_link_browser", "GithubLinkStartView", "POST", _SELF),
    (_A + "views_social_link_browser", "OidcLinkStartView", "POST", _SELF),
    (_A + "views_social_link_browser", "SocialLinkCallbackView", "POST", _SELF),
    (_A + "views_social_login", "AppleSocialLoginView", "POST", _SELF),
    (_A + "views_social_login", "GoogleSocialLoginView", "POST", _SELF),
    (_A + "views_social_login", "OidcSocialLoginView", "POST", _SELF),
    (_A + "views_social_login", "SocialNonceView", "POST", _SELF),
    ("apps.admin_api.views_space_packs", "SpacePackView", "GET",
     (("all", ("manage_makerspace",)), ("filter", ("manage_makerspace",)))),
    ("apps.hardware_requests.renewal_views", "StaffLoanRenewView", "POST",
     (("all", ("accept_request",)), ("filter", ("accept_request",)))),
)
