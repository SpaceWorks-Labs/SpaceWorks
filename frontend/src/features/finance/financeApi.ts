import { t } from "@lingui/core/macro";


import { API_V1_URL, StructuredApiError, staffRequest } from "../../lib/api";
import { readSuccessBody } from "../../lib/api/responseBody";
import { paymentMethodLabel } from "../../lib/money";
import { uploadToStorage } from "../../lib/storageUpload";
import type { Paginated } from "../../lib/usePaginatedQuery";
import { keyed } from "../staff/eventProgramme/useOperationId";

/** Shapes of the lane L5 finance routes (kept local until the generated client catches up). */
export type FinanceAccess = {
  everything: boolean; domains: string[]; machine_type_ids: number[] | null;
  record_domains: string[]; record_everything: boolean;
  default_currency?: string;
};
export type SummaryRow = {
  month: string; domain: string; machine_type: string; currency: string; income: string; other_income: string;
  refunds: string; expenses: string; payouts: string; money_in: string; money_out: string; net: string;
};
export type LedgerEntry = {
  id: number; kind: "receipt" | "expense"; domain: string; machine_type_id: number | null; machine_type_label: string;
  event_id: number | null; category: string; method: string; account: "cash" | "bank"; amount: string;
  currency: string; entry_date: string; description: string; counterparty: string; reference: string;
  source_kind: string; source_id: string; has_receipt: boolean; receipt_kind?: "pdf" | "image" | ""; created_at: string; voided_at: string | null;
  void_reason: string;
  /** Where the workflow that recorded this entry undoes it; blank when the entry itself can be voided. */
  undo_path?: string;
};
export type Page<T> = Paginated<T>;
export type Claim = {
  id: number; payment_id: number; subject_label: string; method: string; reference: string; paid_on: string;
  amount: string; currency: string; status: string; decision_note: string; decided_at: string | null;
  created_at: string; via_pay_link: boolean;
};
export type Confirmation = {
  id: number; payment_id: number; subject_label: string; method: string; reference: string; received_at: string;
  amount: string; currency: string; status: string; decision_note: string; created_at: string;
  decided_at: string | null; proposed_by_me: boolean; from_claim: boolean;
};
export type CaptureFlag = {
  id: number; payment_id: number; subject_label: string; kind: "late" | "duplicate" | "mismatch"; provider: string;
  captured_amount: string | null; captured_currency: string; charge_amount: string; charge_currency: string;
  prior_status: string; flagged_at: string; resolution: string; resolution_note: string;
};
export type Dispute = {
  id: number; payment_id: number; subject_type: string; subject_label: string; provider: string; amount: string;
  currency: string; reason: string; status: "open" | "under_review" | "won" | "lost" | "closed";
  provider_status: string; evidence_due_at: string | null; opened_at: string;
};
export type FinanceEventOption = { id: number; title: string; starts_at: string; timezone_name?: string };
export type EventMoney = {
  event_id: number; event: string; currency: string; income: string; refunds: string; other_income: string;
  expenses: string; payouts: string; spent: string; budget: string | null; budget_left: string | null; net: string;
};

export const DOMAIN_LABELS: Record<string, string> = {
  inventory: t`Inventory`, loans: t`Inventory loans`, machines: t`Machines`, bookings: t`Bookings and rooms`, events: t`Events`,
  membership: t`Membership`, donations: t`Donations and sponsors`, shop: t`Shop`, general: t`General`,
};
export const EXPENSE_CATEGORIES = ["to_buy", "repair", "maintenance", "consumables", "reimbursement", "prize", "rent",
  "utilities", "equipment", "salaries", "software", "events", "other_expense"] as const;
export const RECEIPT_CATEGORIES = ["donation", "grant", "sponsorship", "interest", "venue_fee", "other_income"] as const;
export const METHODS = ["cash", "upi", "bank_transfer", "card", "cheque", "online", "other"] as const;

const CATEGORY_LABELS = (): Record<string, string> => ({
  to_buy: t`To buy`, repair: t`Repair`, maintenance: t`Maintenance`, consumables: t`Consumables`,
  reimbursement: t`Reimbursement`, prize: t`Prize`, rent: t`Rent`, utilities: t`Utilities`, equipment: t`Equipment`,
  salaries: t`Salaries`, software: t`Software`, events: t`Events`, other_expense: t`Other expense`,
  donation: t`Donation`, grant: t`Grant`, sponsorship: t`Sponsorship`, interest: t`Interest`, venue_fee: t`Venue fee`,
  other_income: t`Other income`,
});

/** Translated wording for a ledger category or a payment method code. */
function listSearch(page: number, status = "") {
  const query = new URLSearchParams();
  if (status) query.set("status", status);
  if (page > 1) query.set("page", String(page));
  return query.size ? `?${query}` : "";
}

export function words(value: string) {
  return CATEGORY_LABELS()[value] ?? paymentMethodLabel(value);
}

const space = (id: number) => `/admin/makerspace/${id}`;
const post = (body?: unknown): RequestInit => ({ method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

export const financeKeys = {
  access: (id: number) => ["finance-access", id] as const,
  summary: (id: number, from: string, to: string) => ["finance-summary", id, from, to] as const,
  entries: (id: number, params: string) => ["finance-entries", id, params] as const,
  claims: (id: number, status: string) => ["paid-claims", id, status] as const,
  confirmations: (id: number) => ["settlement-confirmations", id] as const,
  flags: (id: number) => ["capture-flags", id] as const,
  disputes: (id: number) => ["disputes", id] as const,
};

export const financeApi = {
  access: (id: number) => staffRequest<FinanceAccess>(`${space(id)}/finance/access`),
  summary: (id: number, from: string, to: string) =>
    staffRequest<{ start: string; end: string; rows: SummaryRow[] }>(
      `${space(id)}/finance/summary?${new URLSearchParams({ from, to })}`),
  entries: (id: number, params: string) => staffRequest<Page<LedgerEntry>>(`${space(id)}/finance/entries?${params}`),
  createEntry: (id: number, body: Record<string, unknown>, key: string) =>
    staffRequest<LedgerEntry>(`${space(id)}/finance/entries`, { ...post(body), ...keyed(key) }),
  voidEntry: (id: number, entry: number, reason: string) =>
    staffRequest<LedgerEntry>(`${space(id)}/finance/entries/${entry}/void`, post({ reason })),
  receiptUrl: (id: number, entry: number) => staffRequest<{ url: string }>(`${space(id)}/finance/entries/${entry}/receipt-url`),
  receiptUpload: (id: number, contentType: string, size: number) =>
    staffRequest<{ evidence_id: number; upload_url: string; fields: Record<string, string>; method?: string;
      headers?: Record<string, string> }>(`${space(id)}/finance/receipt-upload`, post({ content_type: contentType, size_bytes: size })),
  claims: (id: number, status: string, page = 1) => staffRequest<Page<Claim>>(`${space(id)}/paid-claims${listSearch(page, status)}`),
  decideClaim: (id: number, claim: number, decision: "confirm" | "reject", note = "") =>
    staffRequest<Claim>(`${space(id)}/paid-claims/${claim}/${decision}`, post(decision === "reject" ? { note } : undefined)),
  confirmations: (id: number, page = 1) => staffRequest<Page<Confirmation>>(`${space(id)}/settlements${listSearch(page)}`),
  decideConfirmation: (id: number, row: number, decision: "confirm" | "reject", note = "") =>
    staffRequest<Confirmation>(`${space(id)}/settlements/${row}/${decision}`, post(decision === "reject" ? { note } : undefined)),
  flags: (id: number, page = 1) => staffRequest<Page<CaptureFlag>>(`${space(id)}/capture-flags${listSearch(page)}`),
  resolveFlag: (id: number, flag: number, body: { resolution: string; note?: string }) =>
    staffRequest<CaptureFlag>(`${space(id)}/capture-flags/${flag}/resolve`, post(body)),
  disputes: (id: number, page = 1, status = "") => staffRequest<Page<Dispute>>(`${space(id)}/disputes${listSearch(page, status)}`),
  /** The console's own events list, newest first; it answers only the events this person may see. */
  eventOptions: (id: number, q: string) => staffRequest<{ next: string | null; results: FinanceEventOption[] }>(
    `/admin/makerspaces/${id}/events/?ordering=-starts_at${q ? `&q=${encodeURIComponent(q)}` : ""}`),
  eventMoney: (id: number, event: number) => staffRequest<EventMoney[]>(`${space(id)}/finance/events/${event}`),
  setBudget: (id: number, event: number, currency: string, amount: string) =>
    staffRequest(`${space(id)}/finance/events/${event}/budget`, { method: "PUT", body: JSON.stringify({ currency, amount }) }),
  payLink: (id: number, payment: number, email: string) =>
    staffRequest<{ url: string; expires_at: string; emailed: boolean }>(`${space(id)}/payments/${payment}/pay-link`,
      post({ email })),
};

/** Upload one receipt (photo or PDF) to the staging key the server presigned; returns the evidence id. */
export async function uploadReceipt(makerspaceId: number, file: File) {
  const grant = await financeApi.receiptUpload(makerspaceId, file.type, file.size);
  let response: Response;
  if (grant.method === "PUT") {
    response = await uploadToStorage(grant.upload_url, { method: "PUT", headers: grant.headers, body: file });
  } else {
    const form = new FormData();
    Object.entries(grant.fields).forEach(([key, value]) => form.append(key, value));
    form.append("file", file);
    response = await uploadToStorage(grant.upload_url, { method: "POST", body: form });
  }
  if (!response.ok) throw new Error(t`The receipt upload failed. Try again.`);
  return grant.evidence_id;
}

export { invalidatePaymentViews as invalidateFinance } from "../staff/paymentsApi";

/** Account-less pay-link page calls: plain fetch, no session and no publishable key. */
export async function payLinkRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_V1_URL}/public/pay/${path}`, {
    ...init, headers: { "Content-Type": "application/json" },
  });
  if (!response.ok) throw new StructuredApiError(response.status, await response.json().catch(() => ({})), response.headers);
  return readSuccessBody<T>(response, init?.method);
}

export function financeError(error: unknown) {
  if (error instanceof StructuredApiError) {
    if (error.status === 403) return t`You don't have access to this money.`;
    return error.detail || error.message;
  }
  return error instanceof Error ? error.message : t`Something went wrong. Try again.`;
}

/** COMP-5: the accounting journal export. The preview is JSON; the CSV is a download. */
export type JournalPreview = {
  line_count: number; totals: Record<string, { debit: string; credit: string }>;
  preview: { date: string; account: string; debit: string; credit: string; memo: string; reference: string; currency: string }[];
};
export const journalPath = (id: number, from: string, to: string, currency: string, output: "preview" | "csv") => {
  const params = new URLSearchParams({ date_from: from, date_to: to, output });
  if (currency.trim()) params.set("currency", currency.trim());
  return `${space(id)}/finance/accounting-export?${params}`;
};
export const accountingKeys = {
  preview: (id: number, from: string, to: string, currency: string) => ["finance-accounting", id, from, to, currency] as const,
};
