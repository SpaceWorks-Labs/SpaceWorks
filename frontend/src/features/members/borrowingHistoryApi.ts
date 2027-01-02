import { useQuery } from "@tanstack/react-query";
import { memberRequest } from "../../lib/api";
import { isSurfaceOff, StructuredApiError } from "../../lib/api/errors";

export type BorrowingPeriod = "all" | "current" | "history";
export type OwnBorrowingItem = {
  product_name: string; requested_quantity: number; accepted_quantity: number;
  issued_quantity: number; returned_quantity: number; damaged_quantity: number;
  missing_quantity: number; needs_fix_quantity: number;
};
export type OwnBorrowing = {
  id: number; status: string; created_at: string; issued_at: string | null;
  return_due_at: string | null; closed_at: string | null;
  source: "reviewed_request" | "public_self_checkout" | "admin_direct";
  checked_out_at: string | null; returned_at: string | null;
  items: OwnBorrowingItem[]; returns: { returned_at: string }[];
  /** Decision 221(a): optional until the borrowing-history payload carries renewal eligibility. */
  can_renew?: boolean; renewal_refusal?: string | null;
  /** Renewals this loan may still take; null when renewals are off (#234). */
  renewals_left?: number | null;
  /** Why staff refused it (decision 2266); blank for every other status. */
  rejection_reason?: string;
};
export type OwnBorrowingPage = { count: number; next: string | null; previous: string | null; results: OwnBorrowing[] };

/** A 404 on the first page, with lending on: this person has nothing to do with the space so far. Nothing borrowed, no failure. */
export function neverBorrowedHere(error: unknown, page: number): boolean {
  return page === 1 && error instanceof StructuredApiError && error.status === 404 && !isSurfaceOff(error);
}

export function useOutstandingSelfCheckout(makerspaceId: number | undefined, actorId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["member", "borrowing-history", makerspaceId, actorId, "self-checkout-outstanding"],
    enabled: enabled && Boolean(makerspaceId && actorId), retry: false,
    queryFn: async ({ signal }) => {
      for (let page = 1; page <= 100; page += 1) {
        const rows = await memberRequest<OwnBorrowingPage>(`/member/makerspaces/${makerspaceId}/borrowing-history?period=current&page=${page}`, { signal })
          .catch((error: unknown) => { if (neverBorrowedHere(error, page)) return null; throw error; });
        if (!rows) return false;
        if (rows.results.some(row => row.source === "public_self_checkout" && ["issued", "partially_returned"].includes(row.status))) return true;
        if (!rows.next) return false;
      }
      console.warn("Outstanding self-checkout history exceeded the page limit.");
      return null;
    },
  });
}

export function useOwnBorrowingHistory(makerspaceId: number | undefined, actorId: number | undefined,
  period: BorrowingPeriod, page: number, enabled: boolean) {
  return useQuery({ queryKey: ["member", "borrowing-history", makerspaceId, actorId, period, page],
    queryFn: () => memberRequest<OwnBorrowingPage>(`/member/makerspaces/${makerspaceId}/borrowing-history?period=${period}&page=${page}`),
    enabled: enabled && Boolean(makerspaceId && actorId), retry: false, staleTime: 0, gcTime: 0 });
}
