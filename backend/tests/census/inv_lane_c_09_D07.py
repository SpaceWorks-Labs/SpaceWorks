"""Lane C inventory shard, part 9 (C2): the reviewed answer policy of the lane probes.

Importing never touches the database (`suspended_space_slug` imports lazily). Exports the lane's merged shard names
(`SLOT_ORACLE_OVERRIDES`, decision 1081(2)) and the lane-only tables the probes read: `WITNESSES` (result witnesses of routes that
declare no response schema), `HIDDEN_FOREIGN` (public routes that write for any PUBLIC slug: the foreign value is a suspended space) and
`NATIVE_MEMBER_SURFACE` (member-surface routes a native STAFF grant cannot reach).
"""
# Reviewed result witnesses of routes that declare no response schema: route name -> (status, code, required non-empty fields).
WITNESSES = {
    "member-account-profile": (200, None, ("display_name",)),
    # the serializer lists `pii_masked` as required but omits it for an unmasked reader: the row's own identity is the witness
    "admin-staff-invitation-resend": (200, None, ("id", "email", "makerspace", "role")),
    "admin-staff-invitation-revoke": (200, None, ("id", "email", "makerspace", "role")),
    "public-donation-email-code": (202, None, ("__no_content__",)),
    # `oauth_return` is declared required but only present with `?oauth_state=`: the page keys are the witness (the endpoint row is the actor's own)
    "contract-endpoints": (200, None, ("count", "results")),
    "finance-event-payout-export-download": (200, None, ("__binary__",)),  # a non-empty, non-JSON file body
}


# Public routes that WRITE for any public space slug: a foreign PUBLIC slug is a legitimate gift/pledge to that other space (a
# public space's existence is not secret, 1081(2)), so the foreign value of the browser probe is a SUSPENDED (unservable) space,
# which must conceal with the same 404 as a missing slug. The native probe keeps the reviewed pair below.
# A native STAFF grant (the world's actor holds one; a staff account cannot hold a member grant) is refused 403 "Makerspace target could not be
# resolved" on routes of the member surface that name no makerspace (docs/mobile/MOBILE-API-0.12.0.md:18-26, :195-207): the same refusal for a
# foreign and a missing id; the browser half carries the real home control.
NATIVE_MEMBER_SURFACE = frozenset({
    "auth-account-merge-prove", "auth-account-merge-passkey-options", "auth-account-merge-resend", "auth-account-merge-preview",
    "auth-account-merge-confirm", "auth-account-merge-cancel", "auth-device-detail", "auth-passkey-detail",
    "member-saved-resume-complete", "member-saved-resume-detail", "member-saved-resume-download"})
HIDDEN_FOREIGN = frozenset({"public-donations", "public-donation-pledges", "public-donation-email-code"})
_NATIVE = ((403, "permission_denied"), (403, "permission_denied"), "apps/makerspaces/origin_scope.py:132-138 (decision 1119(b): one text for foreign and missing)")
_PUBLIC = "/api/v1/public/<slug:makerspace_slug>/"
_MEMBER = "/api/v1/member/makerspaces/<int:makerspace_id>/"
SLOT_ORACLE_OVERRIDES = {
    (("public-donations", "POST", _PUBLIC + "donations/give"), "makerspace_slug", "native"): _NATIVE,
    (("public-donation-pledges", "POST", _PUBLIC + "donations/pledges"), "makerspace_slug", "native"): _NATIVE,
    (("public-sponsor-wall", "GET", _PUBLIC + "sponsors"), "makerspace_slug", "native"): _NATIVE,
    (("public-event-sponsors", "GET", _PUBLIC + "events/<uuid:public_token>/sponsors"), "makerspace_slug", "native"): _NATIVE,
    (("public-event-sponsors", "GET", _PUBLIC + "events/<uuid:public_token>/sponsors"), "makerspace_slug", "browser"):
        ((404, "not_found"), (404, "not_found"), "apps/payments/donations/views_public.py:222 (resolve: the event is not in the other space) vs get_public_makerspace"),
    (("member-donations", "GET", _MEMBER + "donations"), "makerspace_id", "browser"):
        ((200, None), (404, "not_found"), "apps/payments/donations/views_member.py:26-30,40-44 (a public space's own gifts of the caller: empty 200)"),
    (("member-pledges", "GET", _MEMBER + "pledges"), "makerspace_id", "browser"):
        ((200, None), (404, "not_found"), "apps/payments/donations/views_member.py:76-80 (a public space's own pledges of the caller: empty 200)"),
    (("member-pledge", "POST", _MEMBER + "pledges/<int:pk>"), "makerspace_id", "browser"):
        ((404, "not_found"), (404, "not_found"), "apps/payments/donations/views_member.py:97 ('Pledge not found.') vs :26-30 ('Makerspace not found.')"),
    (("member-donation-tax-receipt", "GET", _MEMBER + "donations/<int:pk>/tax-receipt.pdf"), "makerspace_id", "browser"):
        ((404, "no_tax_receipt"), (404, "not_found"), "apps/payments/donations/views_member.py:60-62 vs :26-30"),
    (("payment-document-download", "GET", "/api/v1/payment-documents/<int:document_id>/download"), "document_id", "browser"):
        ((403, "permission_denied"), (403, "permission_denied"), "apps/accounts/surface_policy.py:253 ('Invalid document scope.') vs the permission class text"),
    (("payment-document-download", "GET", "/api/v1/payment-documents/<int:document_id>/download"), "document_id", "native"):
        ((403, "permission_denied"), (403, "permission_denied"), "apps/accounts/surface_policy.py:253 ('Invalid document scope.') vs 'A staff role in this makerspace is required.'"),
    (("public-sponsor-wall", "GET", _PUBLIC + "sponsors"), "makerspace_slug", "browser"):
        ((200, None), (404, "not_found"), "apps/payments/donations/views_public.py:206 (public_space: a public space's sponsor wall is public)"),
}


def suspended_space_slug(world):
    """The slug of a space a superadmin paused through `space_controls.services_access.suspend` (unservable: `get_public_makerspace` 404s)."""
    from apps.makerspaces.models import Makerspace
    from apps.space_controls.services_access import suspend
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    from tests.r2_superadmin_local.helpers import REASON, superadmin
    slug = f"d07c-paused-{world.space.pk}"
    if not Makerspace.objects.filter(slug=slug).exists():
        space = live_space(slug, MODULE_KEYS)
        suspend(superadmin(f"d07c-root-{world.space.pk}"), space.pk, REASON)
    return slug


