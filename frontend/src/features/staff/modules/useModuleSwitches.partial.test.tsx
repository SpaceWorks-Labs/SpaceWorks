import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { useModuleSwitches } from "./useModuleSwitches";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

it("says which part of a multi-step switch change was already saved when a later step is refused (UX-B 1.0.0)", async () => {
  staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method === "POST" && String(init.body).includes("events")) throw apiError(409, { detail: "Events cannot be switched on while the space is paused." });
    return {};
  });
  const client = new QueryClient();
  const { result } = renderHook(() => useModuleSwitches(7), { wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> });
  let ok = true;
  await act(async () => {
    ok = await result.current.apply({ steps: [{ kind: "module", key: "bookings", action: "install" }, { kind: "module", key: "events", action: "install" }],
      confirm: null, summary: "Switched on", touched: ["bookings", "events"] });
  });
  expect(ok).toBe(false);
  expect(result.current.error).toBe("Events cannot be switched on while the space is paused. Part of this change was already saved (1 of 2 steps); use Undo to put it back.");
});

it("keeps the plain refusal when nothing was saved", async () => {
  staffRequest.mockImplementation(async () => { throw apiError(403, { detail: "Only a Space Manager can switch areas." }); });
  const client = new QueryClient();
  const { result } = renderHook(() => useModuleSwitches(7), { wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> });
  await act(async () => { await result.current.apply({ steps: [{ kind: "module", key: "events", action: "install" }], confirm: null, summary: "", touched: ["events"] }); });
  expect(result.current.error).toBe("Only a Space Manager can switch areas.");
});
