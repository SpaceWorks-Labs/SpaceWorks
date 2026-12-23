import { t } from "@lingui/core/macro";
import { API_V1_URL, StructuredApiError, getAccessToken, memberRequest, tenantPublicRequest } from "../../lib/api";
import type {
  CampaignCard, CampaignKindEnum, DonationCreate, DonationPage as DonationPageWire, DonationPledgeIntervalEnum,
  GiftStatus as GiftStatusWire, Nonprofit as NonprofitWire, Offline as OfflineWire, OwnClaim,
  PledgeAction as PledgeActionWire, PledgeCreate, PledgeStatus as PledgeStatusWire,
} from "../../generated/api";
import type { Refine } from "../../lib/wireTypes";

// The wire types of `apps/payments/donations/serializers_public.py`, taken from the generated schema (P2-F18).
// `Refine` only narrows fields the serializers declare as plain strings.

/** Decision 242(m): every giver counts in `supporter_count`; only those who chose to be named are listed. */
export type Campaign = Refine<CampaignCard, { kind: CampaignKindEnum }>;
/** Decision 242(m): the space's own legal identity, shown only for a non-profit. */
export type Nonprofit = NonprofitWire;
export type DonationPage = Refine<DonationPageWire, { campaigns: Campaign[] }>;
/** DEFECTS-UXA B2: the giver's own offline claim (open or decided), so a reload still knows "I've paid" was said. */
export type OfflineClaim = OwnClaim;
export type Offline = Refine<OfflineWire, { upi: { vpa?: string; payee_name?: string; uri?: string } | null }>;
/** A claim the space has not decided yet: paying online on top of it would pay twice. */
export const claimIsOpen = (claim?: OfflineClaim | null) => claim?.status === "submitted" || claim?.status === "awaiting_confirmation";
export type GiftStatus = Refine<GiftStatusWire, { status: "pending" | "paid" | "cancelled"; offline: Offline | null }>;
export type Interval = DonationPledgeIntervalEnum;
export type PledgeStatus = Refine<PledgeStatusWire, { interval: Interval; status: "active" | "paused" | "cancelled" }>;
export type PledgeAction = PledgeActionWire;
export type GiverFields = Pick<DonationCreate, "donor_name" | "donor_email" | "email_code" | "wants_tax_receipt"
  | "donor_pan" | "donor_address">;
export type GiftInput = DonationCreate;
export type PledgeInput = PledgeCreate;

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
  /** `key` is one Idempotency-Key per giving intent: a retry with it replays the first gift (P2-F11). */
  give: (slug: string, body: GiftInput, key?: string) => giverRequest<GiftStatus>(`${slugPath(slug)}/donations/give`,
    key ? { ...post(body), headers: { "Idempotency-Key": key } } : post(body)),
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

/** A message the giving pages wrote themselves (already translated), safe to show as it is (decision 2158). */
export class DonationClientError extends Error {}

/** Plain-language errors for the giving forms; field errors join into one line. Raw server or runtime text is
 *  never shown (decision 2084); only the pages' own translated messages pass through. */
export function giveError(error: unknown) {
  if (error instanceof DonationClientError) return error.message;
  if (!(error instanceof StructuredApiError)) return t`Something went wrong. Try again.`;
  const messages: Record<string, string> = {
    idempotency_key_invalid: t`This submission couldn't be identified. Reload the page and try again.`,
    invalid_idempotency_key: t`This submission couldn't be identified. Reload the page and try again.`,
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
  return (code && messages[code]) || t`Something went wrong. Try again.`;
}

/** DRF wraps a field-error dict's `code` in a list; a plain APIException carries it as a string. */
export function errorCode(error: unknown) {
  if (!(error instanceof StructuredApiError)) return undefined;
  const raw = error.body.code;
  return error.code ?? (Array.isArray(raw) && typeof raw[0] === "string" ? raw[0] : undefined);
}
