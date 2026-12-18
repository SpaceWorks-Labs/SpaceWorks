import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { useSaveBillingSettings } from "./plansApi";
import { healthKey } from "./spacesApi";

vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), staffRequest: vi.fn() }));

it("refreshes invoice and space standing after saving the overdue policy", async () => {
  const policy = { auto_enforce_enabled: false, grace_days: 10 };
  vi.mocked(staffRequest).mockResolvedValue(policy);
  const client = new QueryClient();
  const keys = [["platform-hosting-invoices", "open", 1], [...healthKey, "", "", 1], ["staff", "makerspaces", 4]];
  for (const key of keys) client.setQueryData(key, { state: "read_only" });
  const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const { result } = renderHook(useSaveBillingSettings, { wrapper });
  act(() => result.current.mutate(policy));
  await waitFor(() => expect(result.current.isSuccess).toBe(true));
  expect(staffRequest).toHaveBeenCalledWith("/admin/platform/hosting-billing-settings", { method: "PATCH", body: JSON.stringify(policy) }, "platform");
  for (const key of keys) expect(client.getQueryState(key)?.isInvalidated).toBe(true);
});
