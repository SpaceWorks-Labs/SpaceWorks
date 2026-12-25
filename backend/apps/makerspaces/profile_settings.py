"""Audited profile writes shared by staff settings and guided setup."""
from apps.audit import services as audit
from apps.payments.currency_change import confirm_currency_change


def write_profile(actor, makerspace, values, payment=None):
    """Apply validated profile values with the caller holding the row locks."""
    changed = []
    if "default_currency" in values:
        confirm_currency_change(actor, makerspace, payment.default_currency, values["default_currency"],
                                values.get("confirm_reprice", False))
    for field in ("timezone", "country", "opening_hours"):
        if field in values and getattr(makerspace, field) != values[field]:
            setattr(makerspace, field, values[field])
            changed.append(field)
    if "default_currency" in values and payment.default_currency != values["default_currency"]:
        payment.default_currency = values["default_currency"]
        payment.save(update_fields=["default_currency"] if payment.pk else None)
        changed.append("default_currency")
    branding = makerspace.branding_config or {}
    if "support_email" in values and branding.get("support_email", "") != values["support_email"]:
        makerspace.branding_config = {**branding, "support_email": values["support_email"]}
        changed.append("support_email")
    if changed:
        makerspace.save(update_fields=[
            "branding_config" if field == "support_email" else field for field in changed if field != "default_currency"
        ] + ["updated_at"])
        audit.record(actor, "makerspace.updated", makerspace=makerspace,
                     target=makerspace, meta={"fields": sorted(changed)})
