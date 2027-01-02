"""Pinned payments-table classification for test_ledger_immutability_census_cx9_recon (CX9 C6 cell 192).

Migration-reviewed protection, not a count of all BEFORE triggers. Scope-only
guards do not make history immutable; PriceDiscount UPDATE is explicitly allowed.
Runtime checks also pin each protective trigger's name, enabled state and body.
"""
UD = frozenset({"update", "delete"})
D = frozenset({"delete"})
GUARDED = {
    "payments_payment": UD,
    "payments_manualsettlement": UD,
    "payments_refund": UD,
    "payments_paymentdocument": UD,
    "payments_financeattachment": UD,
    "payments_financeobjectcleanup": UD,
    "payments_financeretentionpolicyrevision": UD,
    "payments_payouteligibility": UD,
    "payments_payouthold": UD,
    "payments_payoutexportbatchitem": UD,
    "payments_eventpayoutobligation": D,
    "payments_eventpayoutobligationrevision": UD,
    "payments_eventpayeerevision": UD,
    "payments_eventpayeereview": UD,
    "payments_eventpayoutentry": UD,
    "payments_receiptuse": D,
    "payments_receiptallocationoverride": UD,
    "payments_receiptallocation": UD,
    "payments_ledgerentry": UD,
    "payments_openingbalance": UD,
    "payments_eventfinancebudget": UD,
    "payments_paymentdisputeevent": UD,
    "payments_paymentdispute": UD,
    "payments_paymentclaim": UD,
    "payments_settlementconfirmation": UD,
    "payments_paymentcaptureflag": UD,
    "payments_paymentpaylink": UD,
    "payments_loanfeewaiver": UD,
    "payments_pricediscount": D,
}
MUTABLE = {
    "payments_documentnumbercounter": "Gapless per-year counter advances in the issuing transaction (0050).",
    "payments_donation": "Gift state follows settlement/cancellation (0037).",
    "payments_donationcampaign": "Staff edit and close campaigns (0037).",
    "payments_donationpledge": "Recurring schedule advances or cancels (0037).",
    "payments_donationsettings": "Space donation/80G settings are editable (0037/0047).",
    "payments_donortaxdetail": "Encrypted donor details support maintenance/retention (0037).",
    "payments_eventmoneysettings": "Editable event finance configuration (0026).",
    "payments_eventpayoutcommandreceipt": "0030 validates scope only; no append-only UPDATE/DELETE guard.",
    "payments_financeretentionpolicy": "Current policy changes append separate revisions (0030).",
    "payments_financesweepcursor": "Operational retention cursor advances (0030).",
    "payments_makerspacebillingsettings": "Editable billing policy and document counter (0020).",
    "payments_makerspacepaymentsettings": "Editable optional rail/pricing settings (0005/0014).",
    "payments_makerspacetaxsettings": "Editable tax configuration; snapshots freeze on charges (0031).",
    "payments_payoutexportbatch": "0028 scope-only guard; export batch state remains mutable.",
    "payments_platformstripeconnectsettings": "Operator edits Connect settings (0005).",
    "payments_priceoverride": "Editable rate-card override (0033).",
    "payments_pricingdefault": "Editable rate-card defaults (0033).",
    "payments_pricingdefaultline": "Editable component prices (0033).",
    "payments_processedstripeevent": "Operational provider deduplication record (0002).",
    "payments_refundcase": "Staff decide entitlement state without moving money (0023).",
    "payments_refundpolicy": "Editable refund rules (0023).",
    "payments_sponsor": "Editable sponsor profile (0037).",
    "payments_sponsoreventlink": "Editable event sponsorship association (0037).",
    "payments_sponsorperk": "Editable sponsorship perk (0037).",
    "payments_sponsorshipcharge": "Mutable sponsorship debt state (0037).",
    "payments_sponsortier": "Editable sponsor tier/pricing (0037).",
    "payments_stripeconnectoauthstate": "One-use expiring Connect state (0005).",
}

# table -> (trigger, function, protected events). These are reviewed separately
# from the migration-body reader, so new scope-only triggers cannot certify rows.
PROTECTIVE = {
    "payments_payment": (("payments_payment_terminal_guard", "payments_payment_terminal_guard", UD),
                         ("payments_due_date_guard", "payments_due_date_guard", frozenset({"update"})),
                         ("payments_payment_l5_guard", "payments_payment_l5_guard", frozenset({"update"})),
                         ("payments_payment_l15_guard", "payments_payment_l15_guard", frozenset({"update"})),
                         ("payments_event_snapshot_immutable", "payments_event_snapshot_immutable", frozenset({"update"})),
                         ("payments_programme_generation_immutable", "payments_guard_programme_generation", frozenset({"update"}))),
    "payments_manualsettlement": (("payments_manual_settlement_guard", "payments_manual_settlement_guard", UD),),
    "payments_refund": (("payments_manual_refund_guard", "payments_manual_refund_guard", UD),),
    "payments_paymentdocument": (("payments_document_guard", "payments_document_guard", UD),),
    "payments_eventpayeerevision": (("event_payee_snapshot", "event_payee_snapshot_guard", UD),),
    "payments_eventpayoutobligation": (("event_obligation_delete", "event_finance_delete_guard", D),),
    "payments_receiptuse": (("event_receipt_use_delete", "event_finance_delete_guard", D),),
    "payments_financeattachment": (("event_finance_attachment_delete", "event_finance_delete_guard", D),
        ("finance_attachment_facts_guard", "finance_attachment_facts_guard", frozenset({"update"}))),
    "payments_financeobjectcleanup": (("finance_cleanup_locator_guard", "finance_cleanup_locator_guard", UD),),
    "payments_financeretentionpolicyrevision": (("finance_policy_revision_guard", "finance_policy_revision_guard", UD),),
    "payments_loanfeewaiver": (("payments_loanfeewaiver_l15_guard", "payments_l15_append_only", UD),),
    "payments_pricediscount": (("payments_pricediscount_l15_guard", "payments_l15_append_only", D),),
}
for _table in ("payouteligibility", "payouthold", "payoutexportbatchitem", "eventpayoutobligationrevision",
               "eventpayeereview", "eventpayoutentry", "receiptallocationoverride", "receiptallocation"):
    _name = "payments_" + _table
    PROTECTIVE[_name] = ((_name + "_rg_guard", _name + "_rg_guard", UD),)
for _table in ("ledgerentry", "openingbalance", "eventfinancebudget", "paymentdisputeevent", "paymentdispute",
               "paymentclaim", "settlementconfirmation", "paymentcaptureflag", "paymentpaylink"):
    _name = "payments_" + _table
    PROTECTIVE[_name] = ((_name + "_l5_guard", "payments_l5_append_only", UD),)
PROTECTIVE["payments_ledgerentry"] += (
    ("payments_ledger_event_snapshot_immutable", "payments_event_snapshot_immutable", frozenset({"update"})),
)


def migration_bodies():
    """Frozen forward SQL; no migration execution, rewinds or database access."""
    import re
    from importlib import import_module
    prefix = "apps.payments.migrations."
    specs = (("0016_manual_settlement_ledger", "SETTLEMENT_GUARD_SQL"),
             ("0020_billing_due_refund_amendments", "GUARD_SQL"),
             ("0028_reimbursement_guards", "FORWARD"),
             ("0029_reimbursement_ledger_integrity", "FORWARD"),
             ("0030_finance_cleanup_policy_receipts", "GUARD_SQL"),
             ("0030_finance_cleanup_policy_receipts", "ATTACHMENT_FACTS_SQL"),
             ("0032_l5_ledger_guards", "CHARGE_L5_SQL"),
             ("0032_l5_ledger_guards", "APPEND_ONLY_SQL"),
             ("0034_l15_pricing_guards", "GUARD_SQL"),
             ("0053_capture_refund_balances", "GUARD"),
             ("0055_event_money_snapshots", "IMMUTABLE"),
             ("0057_programme_charge_generation", "GUARD"),
             # The current refund guard: 0066 to 0069 changed conditions; the refusal messages are listed here.
             ("0069_refund_guard_capture_key_frozen", "GUARD_SQL"))
    texts = []
    for module, attr in specs:
        sql = getattr(import_module(prefix + module), attr)
        texts.append("\n".join(sql) if isinstance(sql, list) else sql)
    l5 = import_module(prefix + "0032_l5_ledger_guards")
    texts.extend((l5._charge_guard(True), l5._document_guard(True)))
    pattern = r"CREATE (?:OR REPLACE )?FUNCTION (\w+)\([^)]*\).*?AS \$\$(.*?)\$\$"
    return {name: body for sql in texts for name, body in re.findall(pattern, sql, flags=re.S)}
