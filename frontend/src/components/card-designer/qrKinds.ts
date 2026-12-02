// The layer kinds that draw a QR code. `checkin_qr` is the event badge's check-in code (event ID cards only), so the
// studio's QR rules (square, fully opaque, never below the stock's scan minimum) cover it like the desk and check QRs.
export const QR_KINDS = ["desk_qr", "verify_qr", "checkin_qr"] as const;
export const isQrKind = (kind: string) => (QR_KINDS as readonly string[]).includes(kind);
