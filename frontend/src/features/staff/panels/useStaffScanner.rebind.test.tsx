import { renderHook } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { useStaffScanner } from "./useStaffScanner";
import type { Makerspace } from "./shared";

vi.mock("../../../lib/api", () => ({ staffRequest: vi.fn() }));
vi.mock("./shared", () => ({ useStaffGet: (_key: unknown, path: string) => ({
  data: path === "/auth/me" ? { makerspaces: [{ id: 7, actions: ["manage_qr", "edit_inventory"] }] }
    : { results: [{ id: 21, name: "Angle grinder", tracking_mode: "quantity" }, { id: 22, name: "Bandsaw", tracking_mode: "quantity" }] },
  isLoading: false, isError: false,
}) }));

it("never pre-selects a rebind target, so Save cannot point a label at whatever product sorted first (UX-B 1.0.0)", () => {
  const client = new QueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const { result } = renderHook(() => useStaffScanner({ makerspace: { id: 7 } as Makerspace, makerspaces: [], isSuperadmin: false }), { wrapper });
  expect(result.current.selectedProductId).toBe("");
});
