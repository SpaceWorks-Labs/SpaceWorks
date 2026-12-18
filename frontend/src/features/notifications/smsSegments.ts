/**
 * Mirror of `backend/apps/integrations/messaging/segments.py` (GSM-7 160/152, UCS-2 70/66). The
 * parity test (`smsSegments.test.ts`) pins the same cases the backend preview returns; keep the two in step.
 */
const GSM_BASIC = new Set(Array.from(
  "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞ\u001bÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"));
const GSM_EXTENSION = new Set(Array.from("\f^{}\\[~]|€"));

export type SmsEncoding = "gsm7" | "ucs2";
export type SmsCount = { segments: number; encoding: SmsEncoding; units: number };

export function countSms(body: string): SmsCount {
  const chars = Array.from(body);
  const encoding: SmsEncoding = chars.every(c => GSM_BASIC.has(c) || GSM_EXTENSION.has(c)) ? "gsm7" : "ucs2";
  // UCS-2 counts UTF-16 code units, so an emoji is two.
  const units = encoding === "gsm7" ? chars.reduce((n, c) => n + (GSM_EXTENSION.has(c) ? 2 : 1), 0) : body.length;
  const [single, multipart] = encoding === "gsm7" ? [160, 152] : [70, 66];
  const segments = units === 0 ? 0 : units <= single ? 1 : Math.ceil(units / multipart);
  return { segments, encoding, units };
}
