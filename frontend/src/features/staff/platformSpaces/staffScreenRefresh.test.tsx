import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { VoidInvoiceDialog } from "./InvoiceDialogs";
import { useInvoiceAction, type HostingInvoice } from "./plansApi";
import { useSpaceAction } from "./spacesApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), staffRequest }));

function harness() {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { invalidate, wrapper };
}

beforeEach(() => staffRequest.mockReset().mockResolvedValue({}));

it("invalidates the picker, settings and health after purging a space", async () => {
  const { invalidate, wrapper } = harness();
  const { result } = renderHook(() => useSpaceAction(7, "purge"), { wrapper });
  await act(() => result.current.mutateAsync({ confirm_slug: "lab" }));
  for (const queryKey of [["staff", "makerspaces"], ["makerspaces"], ["makerspace-settings", 7], ["platform-space-health"]]) {
    expect(invalidate).toHaveBeenCalledWith({ queryKey });
  }
});

it("refreshes the space's read-only status after recording an invoice payment", async () => {
  const { invalidate, wrapper } = harness();
  const { result } = renderHook(useInvoiceAction, { wrapper });
  await act(() => result.current.mutateAsync({ path: "8/record-payment", body: { method: "cash" } }));
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["platform-space-health"] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["staff", "makerspaces"] });
});

it("enforces the server's 300-character limit for voiding invoices", () => {
  const { wrapper: Wrapper } = harness();
  const invoice = { id: 8, number: "INV-8", makerspace_name: "Lab", amount_minor: 500, currency: "USD" } as HostingInvoice;
  render(<Wrapper><VoidInvoiceDialog invoice={invoice} onClose={vi.fn()} /></Wrapper>);
  const reason = screen.getByRole("textbox", { name: /Reason/i });
  expect(reason).toHaveAttribute("maxlength", "300");
  fireEvent.change(reason, { target: { value: "x".repeat(301) } });
  expect(screen.getByRole("button", { name: "Void invoice" })).toBeDisabled();
  expect(staffRequest).not.toHaveBeenCalled();
});
