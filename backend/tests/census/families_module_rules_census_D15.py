"""Module rules M1-M6 for the audit-only families (decision 620) and the row builder, shared by every audit-only table."""
M1 = "M1 staff/platform configuration, catalogue, template, destination or schedule edit: the actor is the only affected party and the append-only audit log is the record"
M2 = "M2 own-record self-service: the account holder edits their own profile/token/subscription/session and the HTTP response is the confirmation"
M3 = "M3 read/export/search recorded for audit only; no state another person depends on"
M4 = "M4 immutable scan/evidence/storage record (QR scans and evidence rows are immutable bookkeeping with no recipient)"
M5 = "M5 intake, revocation or helper step whose affected party is told by the owning review/resolution command or sees it in the console; no decision requires a separate notice"
M6 = "M6 ledger/hours/stock/usage adjustment recorded for audit; consequence notices (low stock, hours bank low) come from threshold producers"


def rule(rid, regex, module):
    return (rid, regex, module.split(" ", 1)[1], module.split(" ", 1)[0])
