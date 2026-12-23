import type { Paginated } from "../../../lib/usePaginatedQuery";

/** Local wire contracts until G regenerates the shared OpenAPI client. */
export type FinanceScope = { actorId: number; makerspaceId: number };
/** The server's published action names (`event_payouts/queries.py` `PAYOUT_ACTIONS`, decision 2157); the native apps
 * read the same list. `payoutActions.json` is the shared fixture both test suites pin (line-web-02-r3 F13). */
export const PAYOUT_ACTIONS = ["read", "payee_submit", "payee_reveal", "payee_delete", "hold", "release_hold",
  "acknowledge_eligibility", "payee_verify", "payee_request_correction", "cancel_unpaid", "close_remainder",
  "masked_export", "record", "amend"] as const;
export type PayoutAction = typeof PAYOUT_ACTIONS[number];
export type Actionable = { allowed_actions?: readonly PayoutAction[] };
export const permits = (row: Actionable | undefined, action: PayoutAction) => row?.allowed_actions?.includes(action) === true;
export type Payout = Actionable & { id: string; version: number; event_id: number; event_title: string; currency: string;
  approved_minor: number; effective_paid_minor: number; remaining_minor: number;
  state: "open" | "settled" | "cancelled"; eligibility_status: "eligible" | "held" | "needs_acknowledgement";
  eligibility_revision: number; current_revision_sequence: number | null; coordination_state: "attached" | "detached" };
export type Payee = { id: string; version: number; state: string; country: string; method: string;
  template_key?: string; template_version?: number; masked_details: string; verified: boolean;
  correction?: { reason_code: string; note: string } | null };
export type PayeeProjection = Payee | { state: "payee_not_requested" } | null;
export const collectedPayee = (payee: PayeeProjection | undefined): Payee | undefined => payee && "id" in payee ? payee : undefined;
export type PayoutEntry = { id: string; amount_minor: number; currency: string; method: string; reference: string;
  paid_at: string; amends_id: string | null; is_void: boolean; payee_revision_id: string | null };
export type Hold = { id: string; kind: "eligibility" | "retention"; reason_code: string;
  note?: string; hold_until: string | null; action?: "hold" | "release"; releases_id?: string | null };
/** The server sends the attachment pk as an integer and `bytes` as null until the upload is measured (line-web-02-r4 F6). */
export type Receipt = { id: number; generation: number; mime: string; bytes: number | null; sha256: string;
  state: string; allowed_actions?: readonly "download"[] };
export type DecisionRevision = { id: number; sequence: number; kind: "decision" | "cancellation";
  approved_minor: number; reason_code: string; created_at: string; decision_summary: Record<string, unknown> };
/** Decision 2092: the reason codes the screens offer per command; absent on servers that predate it. */
export type ReasonCodes = Partial<Record<"cancel" | "hold" | "release_hold" | "acknowledge_eligibility" | "verify_payee"
  | "request_payee_correction" | "record" | "amend" | "reveal_payee", readonly string[]>>;
export type PayoutDetail = Payout & { payee: PayeeProjection; entries: PayoutEntry[]; holds?: Hold[];
  attachments?: Receipt[]; revisions?: DecisionRevision[]; expected_pool_version?: number | null;
  eligibility_evidence?: Record<string, unknown>; reason_codes?: ReasonCodes };
export type Page<T> = Paginated<T>;
/** Entries and holds carry no `allowed_actions` on the wire: the obligation's action plus the row's own state decide,
 * as the server does (amend only a chain tip, release only an unreleased hold). */
export const amendable = (payout: PayoutDetail, entry: PayoutEntry) =>
  permits(payout, "amend") && !payout.entries.some(item => item.amends_id === entry.id);
export const releasable = (payout: PayoutDetail, hold: Hold) => permits(payout, "release_hold")
  && hold.action !== "release" && !payout.holds?.some(item => item.releases_id === hold.id);
export type Preview = Actionable & { id: string; expires_at: string; preview: { obligation_id: string; remaining_minor: number; currency: string; masked_payee: string }[] };
export type CurrencyTotals = { currency: string; pool_minor: number | null; awarded_minor: number | null;
  claimed_minor: number | null; approved_minor: number; paid_minor: number; awaiting_payout_minor: number;
  awaiting_payout_count: number; claim_ageing: { label: string; count: number; amount_minor: number }[] | null };
export type FinanceDashboardData = Actionable & { currencies: CurrencyTotals[]; pool_provider_available: boolean };
export type TemplateChoice = readonly [country: string, method: string, key: string, version: number];
export type PayeeContext = Actionable & { payee: PayeeProjection; templates: TemplateChoice[];
  disclosure_version: number; disclosure: string };
export type CommandResult = { id: string; version: number; state: string };
