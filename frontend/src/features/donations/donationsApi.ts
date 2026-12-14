import { t } from "@lingui/core/macro";
import { API_V1_URL, StructuredApiError, getAccessToken, memberRequest, tenantPublicRequest } from "../../lib/api";

// Hand-written mirrors of `apps/payments/donations/serializers_public.py` (lane L18). Swap for the
// generated client once the OpenAPI snapshot is refreshed.
export type Campaign = {
  id: number; kind: "campaign" | "fund"; name: string; slug: string; description: string;
  goal_amount: string | null; raised_amount: string; currency: string; starts_at: string | null; ends_at: string | null;
  /** Decision 242(m): every giver counts; only those who chose to be named are listed. */
  supporter_count?: number; supporters?: string[];
};
/** Decision 242(m): the space's own legal identity, shown only for a non-profit. */
export type Nonprofit = {
  is_nonprofit: boolean; legal_name: string; registration_number: string;
  exemptions: { scheme: string; label: string; number: string }[];
};
export type DonationPage = {
  makerspace: string; intro: string; currency: string; minimum_amount: string; suggested_amounts: string[];
  campaigns: Campaign[]; online_available: boolean; recurring_available: boolean; tax_receipts_available: boolean;
  tax_registration_number: string; guest_allowed: boolean;
  tax_schemes?: string[]; tax_receipt_needs_pan?: boolean; receipt_note?: string; nonprofit?: Nonprofit;
};
/** DEFECTS-UXA B2: the giver's own offline claim (open or decided), so a reload still knows "I've paid" was said. */
export type OfflineClaim = { id: number; method: "upi" | "bank_transfer"; reference: string; paid_on: string;
  status: "submitted" | "awaiting_confirmation" | "confirmed" | "rejected"; decision_note: string; created_at: string };
export type Offline = { instructions: string; upi: { vpa?: string; payee_name?: string; uri?: string } | null; claimable: boolean;
  claim?: OfflineClaim | null };
/** A claim the space has not decided yet: paying online on top of it would pay twice. */
export const claimIsOpen = (claim?: OfflineClaim | null) => claim?.status === "submitted" || claim?.status === "awaiting_confirmation";
export type GiftStatus = {
  id: number; makerspace: string; campaign: string; amount: string; currency: string;
  status: "pending" | "paid" | "cancelled"; payment_status: string; created_at: string; paid_at: string | null;
  receipt_number: string; tax_receipt_number: string; donor_pan_masked: string; online_available: boolean;
  receipt_note?: string;
  checkout_url: string; status_token: string; offline: Offline | null;
};
export type Interval = "monthly" | "quarterly" | "yearly";
export type PledgeStatus = {
  id: number; makerspace: string; campaign: string; amount: string; currency: string; interval: Interval;
  status: "active" | "paused" | "cancelled"; starts_on: string; next_due_on: string; donor_pan_masked: string;
  manage_token: string;
};
export type PledgeAction = { action: "pause" | "resume" | "cancel" | "update"; amount?: string | null; interval?: Interval | null };
export type GiverFields = {
  donor_name?: string; donor_email?: string; email_code?: string;
  wants_tax_receipt?: boolean; donor_pan?: string; donor_address?: string;
};
export type GiftInput = GiverFields & { amount: string; campaign?: number | null; note?: string; recognize_publicly?: boolean };
export type PledgeInput = GiverFields & { amount: string; interval: Interval; campaign?: number | null };

export const INTERVAL_LABELS: Record<Interval, string> = { monthly: t`Every month`, quarterly: t`Every quarter`, yearly: t`Every year` };

export const donationKeys = {
  page: (slug: string) => ["donation-page", slug] as const,
  gift: (token: string) => ["donation-link", token] as const,
  pledge: (token: string) => ["pledge-link", token] as const,
  memberGifts: (id: number) => ["member-donations", id] as const,
  memberPledges: (id: number) => ["member-pledges", id] as const,
};

export const signedIn = () => Boolean(getAccessToken("person"));

/**
 * Giving and a guest's own signed links are browser flows no API-client scope reaches, so they go
 * without the publishable key (like pay links). A signed-in giver sends their own session.
 */
export async function giverRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  if (signedIn() && init.method && init.method !== "GET") return memberRequest<T>(path, init);
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");
  const response = await fetch(`${API_V1_URL}${path}`, { ...init, headers });
  if (response.status === 202 || response.status === 204) return undefined as T;
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new StructuredApiError(response.status, body);
  return body as T;
}

const post = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });
const slugPath = (slug: string) => `/public/${encodeURIComponent(slug)}`;
const token = (value: string) => encodeURIComponent(value);

export const donationsApi = {
  page: (slug: string) => tenantPublicRequest<DonationPage>(slug, `${slugPath(slug)}/donations`),
  sendCode: (slug: string, email: string) => giverRequest<void>(`${slugPath(slug)}/donations/email-code`,
    { method: "POST", body: JSON.stringify({ donor_email: email }) }),
  give: (slug: string, body: GiftInput) => giverRequest<GiftStatus>(`${slugPath(slug)}/donations/give`, post(body)),
  pledge: (slug: string, body: PledgeInput, key: string) => giverRequest<PledgeStatus>(`${slugPath(slug)}/donations/pledges`,
    { ...post(body), headers: { "Idempotency-Key": key } }),
  gift: (value: string) => giverRequest<GiftStatus>(`/public/donation-links/${token(value)}`),
  checkout: (value: string) => giverRequest<GiftStatus>(`/public/donation-links/${token(value)}/checkout`,
    { method: "POST" }),
  claim: (value: string, body: { reference: string; paid_on: string }) =>
    giverRequest<{ id: number; status: string }>(`/public/donation-links/${token(value)}/claim`, post(body)),
  taxReceiptUrl: (value: string) => `${API_V1_URL}/public/donation-links/${token(value)}/tax-receipt.pdf`,
  guestPledge: (value: string) => giverRequest<PledgeStatus>(`/public/pledge-links/${token(value)}`),
  changeGuestPledge: (value: string, body: PledgeAction) =>
    giverRequest<PledgeStatus>(`/public/pledge-links/${token(value)}`, { method: "POST", body: JSON.stringify(body) }),
  memberGifts: (id: number) => memberRequest<GiftStatus[]>(`/member/makerspaces/${id}/donations`),
  memberPledges: (id: number) => memberRequest<PledgeStatus[]>(`/member/makerspaces/${id}/pledges`),
  changeMemberPledge: (id: number, pledge: number, body: PledgeAction) =>
    memberRequest<PledgeStatus>(`/member/makerspaces/${id}/pledges/${pledge}`, post(body)),
  memberReceiptPath: (id: number, gift: number) => `/member/makerspaces/${id}/donations/${gift}/tax-receipt.pdf`,
};

/** Plain-language errors for the giving forms; field errors join into one line. */
export function giveError(error: unknown) {
  if (!(error instanceof StructuredApiError)) return error instanceof Error ? error.message : t`Something went wrong. Try again.`;
  const messages: Record<string, string> = {
    idempotency_key_invalid: t`This submission couldn't be identified. Reload the page and try again.`,
    idempotency_key_reused: t`This submission belongs to another pledge. Review your pledges before submitting again.`,
    donor_identity_required: t`Sign in, or give your name, email and the code we emailed you.`,
    amount_below_minimum: t`That amount is below the smallest gift here.`,
    campaign_closed: t`That campaign isn't taking gifts right now.`,
    tax_receipts_unavailable: t`This space doesn't issue tax receipts right now.`,
    pan_invalid: t`Enter a valid 10-character PAN, like ABCDE1234F.`,
    address_required: t`An 80G receipt needs your postal address.`,
    feature_disabled: t`Giving is turned off here.`,
  };
  if (error.status === 429) return t`Too many tries. Wait a minute and try again.`;
  const code = errorCode(error);
  return (code && messages[code]) || error.message;
}

/** DRF wraps a field-error dict's `code` in a list; a plain APIException carries it as a string. */
export function errorCode(error: unknown) {
  if (!(error instanceof StructuredApiError)) return undefined;
  const raw = error.body.code;
  return error.code ?? (Array.isArray(raw) && typeof raw[0] === "string" ? raw[0] : undefined);
}
