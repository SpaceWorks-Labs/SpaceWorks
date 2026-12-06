import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { NeedsFixShelf } from "./NeedsFixShelf";
import type { Makerspace } from "./shared";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest: request }));

it("pages the repair shelf instead of hiding rows past the first 24", async () => {
  request.mockImplementation(async (path: string) => ({ count: 30, next: null,
    results: [{ id: path.includes("page=2") ? 99 : 1, name: path.includes("page=2") ? "Page two tool" : "Page one tool", needs_fix_quantity: 1, available_quantity: 1, total_quantity: 2 }] }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><NeedsFixShelf makerspace={{ id: 7 } as Makerspace} /></QueryClientProvider>);
  expect(await screen.findByText("Page one tool")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(await screen.findByText("Page two tool")).toBeInTheDocument();
  await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/inventory/needs-fix?makerspace=7&page=2"));
});
