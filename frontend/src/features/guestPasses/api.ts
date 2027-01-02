// Decision 223 (L1a/L1b/L4): guest passes, day passes and the guest policy. Hand-typed like the
// neighbouring feature api modules, so a regenerated client cannot shift these shapes under us.
import { t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import type { GuestPassStaffInvitation, MemberWaiverResponse } from "../../generated/api";
import { memberRequest, staffRequest, StructuredApiError, tenantPublicRequest } from "../../lib/api";
import { eligibilityMessage } from "../../lib/eligibilityCopy";

export type PassKind = "event" | "sponsored" | "day";
export type PassStatus = "issued" | "active" | "expired" | "revoked" | "converted";
export type BorrowMode = "none" | "on_site" | "full_with_deposit";
export type MachineMode = "none" | "supervised" | "after_induction_cert";
export type Entitlements = { borrow?: BorrowMode; machines?: MachineMode };
export type Paged<T> = { count: number; next: string | null; previous: string | null; results: T[] };

export type StaffPass = {
  id: number; kind: PassKind; status: PassStatus; valid_from: string; valid_until: string;
  holder_id: number; holder_name: string; holder_email: string; holder_is_walk_in?: boolean; sponsor_id: number | null; sponsor_name: string;
  product_id: number | null; entitlements: Entitlements; waiver_version: string | null; waiver_accepted_at: string | null;
  payment_status: string | null; revoked_at: string | null; revoked_reason: string; converted_membership_id: number | null;
  created_at: string;
};
export type HolderPass = {
  id: number; kind: PassKind; status: PassStatus; valid_from: string; valid_until: string; entitlements: Entitlements;
  sponsor_name: string; waiver_accepted: boolean; waiver_required: boolean; payment_status: string | null;
  wallet_platforms?: string[];
  /** What the desk scans or types to check the pass (decision 2263a); empty unless the pass can be used. */
  code?: string;
};
/** The standard page of the holder's passes, newest first (line-web-02-r3 F9); `passes` repeats `results` for older clients. */
export type HolderPasses = Paged<HolderPass> & { passes: HolderPass[]; visits_30d: number; join_threshold: number; should_prompt_join: boolean };
export type SponsoredGuest = { id: number; guest_name: string; pass_date: string; status: PassStatus; items_outstanding: boolean };
/** An address this member invited today that still uses one of their places (decision 2290). */
export type SponsorInvite = { email: string; invited_at: string; ends_at: string };
type OpenInvitation = { id: number; day: string; valid_until: string; sponsor_name: string; product_name: string };
/** An address staff invited; nothing says whether it has an account (decision 2292b). `blocked_by`: the guest cannot
 * accept any more, because the sponsor or the staff member who sent it no longer qualifies. */
export type StaffInvitation = OpenInvitation & { email: string; created_at: string } & Partial<Pick<GuestPassStaffInvitation, "blocked_by">>;
export type StaffInvited = { detail: string; invitation: StaffInvitation };
/** The same invitation as the invited person sees it. */
export type GuestInvitation = OpenInvitation & { amount: string; currency: string };
export type DayPassOffer = { id: number; name: string; amount: string; currency: string };
/** persona-fx-public F9: the signed-in list also says what the pass allows (the public list never does). */
export type MemberDayPassOffer = DayPassOffer & { entitlements?: Entitlements };
export type DayPassProduct = DayPassOffer & {
  entitlements: Entitlements; daily_cap: number | null; is_public: boolean; is_active: boolean; archived_at: string | null;
};
export type PurchaseResult = { pass_id: number; status: string; payment_id: number | null; payment_status: string | null; amount: string; currency: string };
export type GuestPassPolicy = {
  guest_borrowing_mode: BorrowMode; guest_machine_mode: MachineMode; sponsored_liability: "guest" | "sponsor";
  walk_in_registration_creates: "guest_pass" | "membership"; waiver_required_on_site: boolean; waiver_gate_without_passes: boolean;
  sponsor_min_tenure_days: number; max_concurrent_guests_per_sponsor: number; sponsor_must_be_present: boolean;
  visits_before_join_prompt: number; hard_visit_cap: number | null; day_pass_daily_cap: number | null;
};
export type ScanResult = {
  valid: boolean; reason: string; pass_id: number | null; holder_name: string; kind: string;
  valid_until: string | null; entitlements: Entitlements;
};
export type PersonRef = { holder_email: string } | { holder_id: number };

const json = (method: string, body?: unknown): RequestInit => ({ method, body: JSON.stringify(body ?? {}) });
const admin = (id: number) => `/admin/makerspaces/${id}`;
const member = (id: number) => `/member/makerspaces/${id}`;

export const guestKeys = {
  all: (id: number) => ["guest-passes", id] as const,
  roster: (id: number, filters: Record<string, string>) => ["guest-passes", id, "roster", filters] as const,
  policy: (id: number) => ["guest-passes", id, "policy"] as const,
  products: (id: number) => ["guest-passes", id, "products"] as const,
  staffInvitations: (id: number) => ["guest-passes", id, "invitations"] as const,
  invitations: (id: number) => ["member", "guest-passes", id, "invitations"] as const,
  mine: (id: number) => ["member", "guest-passes", id, "mine"] as const,
  sponsored: (id: number) => ["member", "guest-passes", id, "sponsored"] as const,
  /** Below `sponsored`, so refreshing the guests refreshes the open invitations too. */
  sponsorInvites: (id: number) => ["member", "guest-passes", id, "sponsored", "invitations"] as const,
  offers: (id: number) => ["member", "guest-passes", id, "day-passes"] as const,
  publicOffers: (slug: string) => ["public", slug, "day-passes"] as const,
  waiver: (id: number) => ["member", "guest-waiver", id] as const,
};

/** The space's current waiver as `/member/makerspaces/<id>/waiver` and a 409 `waiver_changed` both carry it. */
export type MemberWaiver = MemberWaiverResponse;

/**
 * DEEP-UX-3: the staff pass roster as a reusable hook (the Requests hub and the Members > Guests desk).
 * Filters are the server's: status, kind, q, sponsor, holder, event, id, page. The key starts with
 * `guestKeys.all(spaceId)`, which every pass mutation invalidates.
 */
export function useGuestPassRoster(makerspaceId: number, filters: Record<string, string>, enabled = true) {
  const clean = Object.fromEntries(Object.entries(filters).filter(([, value]) => value));
  return useQuery({ queryKey: guestKeys.roster(makerspaceId, clean), queryFn: () => guestStaffApi.roster(makerspaceId, clean), enabled });
}

/** The console query that opens the guest desk on one pass (stable detail link). */
export const guestPassLinkQuery = (passId: number) => ({ section: "guests", pass_id: passId });

export const guestStaffApi = {
  roster: (id: number, filters: Record<string, string>) =>
    staffRequest<Paged<StaffPass>>(`${admin(id)}/guest-passes?${new URLSearchParams(filters)}`),
  issue: (id: number, input: PersonRef & { sponsor_id?: number; day?: string; operation_id?: string }) =>
    staffRequest<StaffPass | StaffInvited>(`${admin(id)}/guest-passes`, json("POST", input)),
  sell: (id: number, input: PersonRef & { product_id: number; day?: string; operation_id?: string }) =>
    staffRequest<PurchaseResult | StaffInvited>(`${admin(id)}/guest-passes/sell`, json("POST", input)),
  invitations: (id: number) => staffRequest<StaffInvitation[]>(`${admin(id)}/guest-passes/invitations`),
  withdrawInvitation: (id: number, invitationId: number) =>
    staffRequest<void>(`${admin(id)}/guest-passes/invitations/${invitationId}/withdraw`, json("POST")),
  revoke: (id: number, passId: number, reason: string) =>
    staffRequest<StaffPass>(`${admin(id)}/guest-passes/${passId}/revoke`, json("POST", { reason })),
  stampWaiver: (id: number, passId: number) => staffRequest<StaffPass>(`${admin(id)}/guest-passes/${passId}/waiver`, json("POST")),
  scan: (id: number, token: string) => staffRequest<ScanResult>(`${admin(id)}/guest-passes/scan`, json("POST", { token })),
  policy: (id: number) => staffRequest<GuestPassPolicy>(`${admin(id)}/guest-pass-policy`),
  savePolicy: (id: number, next: Partial<GuestPassPolicy>) =>
    staffRequest<GuestPassPolicy>(`${admin(id)}/guest-pass-policy`, json("PATCH", next)),
  products: (id: number) => staffRequest<DayPassProduct[]>(`${admin(id)}/day-pass-products`),
  createProduct: (id: number, input: Partial<DayPassProduct>) =>
    staffRequest<DayPassProduct>(`${admin(id)}/day-pass-products`, json("POST", input)),
  updateProduct: (id: number, productId: number, input: Partial<DayPassProduct>) =>
    staffRequest<DayPassProduct>(`${admin(id)}/day-pass-products/${productId}`, json("PATCH", input)),
  archiveProduct: (id: number, productId: number) =>
    staffRequest<DayPassProduct>(`${admin(id)}/day-pass-products/${productId}/archive`, json("POST")),
};

export const guestMemberApi = {
  mine: (id: number, page = 1) => memberRequest<HolderPasses>(`${member(id)}/guest-passes${page > 1 ? `?page=${page}` : ""}`),
  /** `version` is the waiver the person read (P7-F11): a newer one answers 409 `waiver_changed` with its text. */
  acceptWaiver: (id: number, passId: number, version?: string) =>
    memberRequest<HolderPass>(`${member(id)}/guest-passes/${passId}/accept-waiver`, json("POST", { accepted: true, ...(version ? { version } : {}) })),
  wallet: (id: number, passId: number, platform: string) =>
    memberRequest<{ platform: string; url: string; expires_in: number | null }>(`${member(id)}/guest-passes/${passId}/wallet/${platform}`, json("POST")),
  /** With `?page` the server answers the standard page (without it, the legacy bare list of the newest 100). */
  sponsored: async (id: number, page = 1): Promise<Paged<SponsoredGuest>> => {
    const body = await memberRequest<Paged<SponsoredGuest> | SponsoredGuest[]>(`${member(id)}/guest-passes/sponsored?page=${page}`);
    return Array.isArray(body) ? { count: body.length, next: null, previous: null, results: body } : body;
  },
  sponsor: (id: number, email: string, operationId: string) =>
    memberRequest<{ detail: string }>(`${member(id)}/guest-passes/sponsored`, json("POST", { email, operation_id: operationId })),
  revokeSponsored: (id: number, passId: number, reason: string) =>
    memberRequest<SponsoredGuest>(`${member(id)}/guest-passes/sponsored/${passId}/revoke`, json("POST", { reason })),
  sponsorInvites: (id: number) => memberRequest<SponsorInvite[]>(`${member(id)}/guest-passes/sponsored/invitations`),
  /** The answer is the same for every address, invited or not. */
  takeBackInvite: (id: number, email: string) =>
    memberRequest<{ detail: string }>(`${member(id)}/guest-passes/sponsored/invitations/withdraw`, json("POST", { email })),
  invitations: (id: number) => memberRequest<GuestInvitation[]>(`${member(id)}/guest-passes/invitations`),
  /** Sends back what the person read; a changed price or pass answers 409 `offer_changed` with the present offer. */
  acceptInvitation: (id: number, offer: GuestInvitation) =>
    memberRequest<HolderPass>(`${member(id)}/guest-passes/invitations/${offer.id}/accept`,
      json("POST", { amount: offer.amount, currency: offer.currency, product_name: offer.product_name })),
  offers: (id: number) => memberRequest<MemberDayPassOffer[]>(`${member(id)}/day-passes`),
  purchase: (id: number, productId: number, input: { day?: string; operation_id: string }) =>
    memberRequest<PurchaseResult>(`${member(id)}/day-passes/${productId}/purchase`, json("POST", input)),
};

export const publicDayPasses = (slug: string) => tenantPublicRequest<DayPassOffer[]>(slug, `/public/${slug}/day-passes`);

/** A fresh idempotency key, so a double-click or a retry never issues or sells twice. */
export const operationId = () => (globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`);

/** Plain-language copy for a refusal, falling back to the server's own sentence. */
export function guestErrorText(error: unknown, fallback = t`Something went wrong. Try again.`): string {
  const known = eligibilityMessage(error);
  if (known) return known;
  if (error instanceof StructuredApiError) return error.detail ?? error.message;
  return error instanceof Error ? error.message : fallback;
}

/** `holder_email` for something that looks like an address, else `holder_id` for a number. */
export function personRef(value: string): PersonRef | null {
  const text = value.trim();
  if (/^\d+$/.test(text)) return { holder_id: Number(text) };
  return text.includes("@") ? { holder_email: text } : null;
}
