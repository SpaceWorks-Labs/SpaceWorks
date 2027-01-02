import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { PrinterServiceConsole } from "./PrinterServiceConsole";
import { blankServiceDraft } from "./serviceDrafts";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

it("reuses the same reprint key after a lost response", async () => {
  const keys: (string | null)[] = [];
  staffRequest.mockImplementation(async (path: string, request?: RequestInit) => {
    if (path.endsWith("/41/reprint")) {
      keys.push(new Headers(request?.headers).get("Idempotency-Key"));
      if (keys.length === 1) throw new Error("No response");
      return { id: 42, status: "accepted" };
    }
    return [];
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const kind = { id: 1, slug: "3d_printer", name: "3D printer", icon: "", is_builtin: true,
    managing_action: "manage_printing", makerspace: null };
  render(<QueryClientProvider client={client}>
    <PrinterServiceConsole makerspaceId={3} canManage printingEnabled reportsEnabled={false} machineType={kind}
      machines={[]} pools={[]} draft={{ ...blankServiceDraft(), action: { id: 41, name: "reprint" } }} setDraft={vi.fn()} />
  </QueryClientProvider>);
  const dialog = await screen.findByRole("dialog", { name: "Reprint job" });
  const reprint = () => within(dialog).getByRole("button", { name: "Reprint job" });
  fireEvent.click(reprint());
  await within(dialog).findByText("No response");
  fireEvent.click(reprint());
  await waitFor(() => expect(keys).toHaveLength(2));
  expect(keys[0]).toMatch(/^[a-f\d-]{36}$/i);
  expect(keys[1]).toBe(keys[0]);
});
