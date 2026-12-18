import { QueryClient, matchQuery } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { areaKeys } from "../staff/areaPayments/areaPaymentsApi";
import { invalidatePaymentViews } from "../staff/paymentsApi";
import { accountingKeys, financeKeys, invalidateFinance } from "./financeApi";

it.each([invalidateFinance, invalidatePaymentViews])("refreshes Finance and Payments using live query prefixes", refresh => {
  const client = new QueryClient();
  const id = 7;
  const queries = [
    financeKeys.summary(id, "", ""), financeKeys.entries(id, ""), financeKeys.claims(id, "submitted"),
    financeKeys.confirmations(id), financeKeys.flags(id), accountingKeys.preview(id, "", "", ""),
    areaKeys.list(id, {}), areaKeys.summary(id), areaKeys.claims(id, "events"),
    ["payment-documents", "staff", id], ["dashboard", id],
    ...["payments-ledger", "revenue-over-time", "cash-book", "accounting-journal", "payment-cash-book", "payment-reconciliation"]
      .map(report => ["operations-report", report, id, "", "", "day"]),
  ];
  for (const key of queries) client.setQueryData(key, {});
  const invalidate = vi.spyOn(client, "invalidateQueries");
  refresh(client, id);
  const cache = client.getQueryCache().getAll();
  for (const [filters] of invalidate.mock.calls) {
    expect(cache.some(query => matchQuery(filters ?? {}, query)), JSON.stringify(filters)).toBe(true);
  }
  for (const query of cache) expect(query.state.isInvalidated, JSON.stringify(query.queryKey)).toBe(true);
});
