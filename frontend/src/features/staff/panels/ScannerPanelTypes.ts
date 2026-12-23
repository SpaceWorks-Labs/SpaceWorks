export type ResolveTarget =
  | { type: "product"; id: number; name: string }
  | { type: "asset"; id: number; asset_tag: string; product: string; status: string }
  | { type: "box"; id: number; label: string; code: string };
export type ResolvedQr = { id: number; makerspace: number; makerspace_id?: number; payload: string; status: string; source?: "spaceworks" | "external" };
/** persona-fx-lending F5: the reviewed loan holding a scanned box or unit; only sent to staff who take returns. */
export type ActiveLoan = { request_id: number; borrower_display: string; due_at: string | null;
  /** Which surface takes the tool back (persona-fx-lending-r2 F5); absent from older servers means reviewed. */
  source?: "reviewed" | "self_checkout" | "direct"; loan_id?: number | null };
export type Resolved = { qr: ResolvedQr; target: ResolveTarget; allowed_actions: string[]; active_loan?: ActiveLoan | null };
export type Rebound = { qr: ResolvedQr; target: ResolveTarget };
export type BoxContents = {
  products: { id: number; name: string; available_quantity: number }[];
  assets: { id: number; asset_tag: string; product: string; status: string }[];
};
export type ListResponse<T> = T[] | { results: T[] };

export function rows<T>(data?: ListResponse<T>) {
  if (!data) return [];
  return Array.isArray(data) ? data : data.results;
}
