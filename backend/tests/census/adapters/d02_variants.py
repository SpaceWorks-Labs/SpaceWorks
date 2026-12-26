"""Request serializers that choose their real variant at runtime (the declared class has no fields of its own).

ClaimReviewCommand (event_reimbursements/serializers_finance.py) is a selector: ``to_internal_value`` picks
ClaimRecommendationCommand or ClaimDecisionCommand from ``data["mode"]`` and refuses any other body with
``review_mode_required``. Its declared fields are empty, so the shared classifier calls it bodyless and the sampler
builds ``{}``. The route is NOT bodiless (the view reads the body and dispatches on mode), so it is resolved to the
variant that makes the keyed, state-changing decision; the variant is validated by the real serializer as always.
"""


def variant(schema):
    """The serializer class a runtime-selecting wrapper dispatches to for the replayed command; others unchanged."""
    from apps.event_reimbursements.serializers_finance import ClaimDecisionCommand, ClaimReviewCommand
    kind = schema if isinstance(schema, type) else type(schema)
    return ClaimDecisionCommand if issubclass(kind, ClaimReviewCommand) else schema


def constructor(schema, world, options, values, operation):
    """d09_construction.validated on the resolved variant (same complete validation, same fallbacks)."""
    from tests.census.adapters.d09_construction import validated
    return validated(variant(schema), world, options, values, operation)


# (view, mounted action) -> serializer class: a polymorphic request annotation whose branch the MOUNTED action and the
# world's state decide, which static reachability cannot (``select_variant`` needs one branch left, and a cancel keeps
# both: the legacy empty body for a v1 campaign, the versioned command for a v2 composer draft).
EXPLICIT = {
    # views_broadcasts.EventBroadcastActionView.post: action == "cancel" and campaign.render_schema_version == 2 ->
    # BroadcastCommandSerializer(data=request.data). d02_family_c.composer builds exactly that v2 draft.
    ("apps.events.views_broadcasts.EventBroadcastActionView", "cancel"):
        ("apps.events.serializers_broadcasts", "BroadcastCommandSerializer"),
    # views_profile.MeView.patch: a body naming dismiss_mfa_reminder takes the reminder branch, every other body the
    # locale decoder, so both branches stay reachable; the locale change is the one that writes the audit row.
    ("apps.accounts.views_profile.MeView", None):
        ("apps.accounts.serializers_locale", "PreferredLocaleUpdateSerializer"),
}


def explicit(operation):
    """The serializer class recorded for this mounted view+action, or None (the shared selection applies)."""
    action = (getattr(operation.callback, "initkwargs", None) or {}).get("action")
    target = EXPLICIT.get((getattr(operation, "view_key", None), action))
    if target is None:
        return None
    from importlib import import_module
    return getattr(import_module(target[0]), target[1])
