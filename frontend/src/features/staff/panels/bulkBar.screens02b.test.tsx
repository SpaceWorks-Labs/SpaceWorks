import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { useBulkLabelBatch } from "./useBulkLabelBatch";
import { useBulkSelfCheckout } from "./useBulkSelfCheckout";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual("../../../lib/api"), staffRequest }));
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider>);
beforeEach(() => { staffRequest.mockReset(); });

function Labels() {
  const bulk = useBulkLabelBatch({ makerspaceId: 7, selectedIds: [27], enabled: true });
  return <>{bulk.actions.map(action => <button key={action.label} type="button" onClick={action.onClick}>{action.label}</button>)}{bulk.dialog}</>;
}
function Checkout({ ids }: { ids: number[] }) {
  const bulk = useBulkSelfCheckout({ makerspaceId: 7, selectedIds: ids, rows: [], invalidate: vi.fn(), beforeOpen: vi.fn() });
  return <>{bulk.actions.map(action => <button key={action.label} type="button" onClick={action.onClick}>{action.label}</button>)}<p>{bulk.message}</p>{bulk.dialog}</>;
}

describe("adding to a label batch (screens-02b F23)", () => {
  it("still fills that batch after the dialog was closed and opened again, and reloads the drafts (r2 F8)", async () => {
    let adds = 0;
    staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path.endsWith("/items/bulk")) { adds += 1; if (adds === 1) throw new StructuredApiError(503, { detail: "Try later." }); return { added: 1, skipped: [] }; }
      if (init?.method === "POST") return { id: 8, title: "Shelf A", status: "draft" };
      return { count: 1, next: null, previous: null, results: [{ id: 3, title: "Old draft", status: "draft" }] };
    });
    wrap(<Labels />);
    const lists = () => staffRequest.mock.calls.filter(([, init]) => !init?.method).length;
    fireEvent.click(screen.getByRole("button", { name: "Add to label batch" }));
    await screen.findByRole("option", { name: "Old draft" });
    fireEvent.change(screen.getByLabelText("Label batch"), { target: { value: "new" } });
    fireEvent.change(screen.getByLabelText("New batch title"), { target: { value: "Shelf A" } });
    const before = lists();
    fireEvent.click(screen.getByRole("button", { name: "Add labels" }));
    expect(await screen.findByText("Try later.")).toBeVisible();
    await waitFor(() => expect(lists()).toBeGreaterThan(before));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    fireEvent.click(screen.getByRole("button", { name: "Add to label batch" }));
    expect(await screen.findByLabelText("New batch title")).toHaveValue("Shelf A");
    await waitFor(() => expect(screen.getByRole("button", { name: "Add labels" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Add labels" }));
    await waitFor(() => expect(adds).toBe(2));
    expect(staffRequest.mock.calls.filter(([path, init]) => init?.method === "POST" && String(path).endsWith("/qr-print-batches"))).toHaveLength(1);
  });

  it("fills the batch it already made when the first try stopped half way", async () => {
    let adds = 0;
    staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path.endsWith("/items/bulk")) { adds += 1; if (adds === 1) throw new StructuredApiError(503, { detail: "Try later." }); return { added: 1, skipped: [] }; }
      if (init?.method === "POST") return { id: 8, title: "Shelf A", status: "draft" };
      return { count: 0, next: null, previous: null, results: [] };
    });
    wrap(<Labels />);
    fireEvent.click(screen.getByRole("button", { name: "Add to label batch" }));
    fireEvent.change(await screen.findByLabelText("New batch title"), { target: { value: "Shelf A" } });
    await waitFor(() => expect(screen.getByRole("button", { name: "Add labels" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Add labels" }));
    expect(await screen.findByText("Try later.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Add labels" }));
    await waitFor(() => expect(adds).toBe(2));
    expect(staffRequest.mock.calls.filter(([path, init]) => init?.method === "POST" && String(path).endsWith("/qr-print-batches"))).toHaveLength(1);
  });

  it("offers a draft batch from the second page", async () => {
    staffRequest.mockImplementation(async (path: string) => path.includes("page=2")
      ? { count: 2, next: null, previous: null, results: [{ id: 2, title: "Old draft", status: "draft" }] }
      : { count: 2, next: "next", previous: null, results: [{ id: 1, title: "Printed", status: "printed" }] });
    wrap(<Labels />);
    fireEvent.click(screen.getByRole("button", { name: "Add to label batch" }));
    expect(await screen.findByRole("option", { name: "Old draft" })).toBeInTheDocument();
  });
});

describe("bulk self-checkout (screens-02b S5, F22)", () => {
  it("sends five changes at a time and counts them all", async () => {
    let open = 0, most = 0;
    staffRequest.mockImplementation(async () => { open += 1; most = Math.max(most, open); await new Promise(resolve => setTimeout(resolve, 1)); open -= 1; return {}; });
    wrap(<Checkout ids={Array.from({ length: 12 }, (_, index) => index + 1)} />);
    fireEvent.click(screen.getByRole("button", { name: "Allow self-checkout" }));
    fireEvent.click(await screen.findByRole("button", { name: "Allow" }));
    expect(await screen.findByText("12 of 12 items updated.")).toBeVisible();
    expect(most).toBe(5);
    expect(staffRequest).toHaveBeenCalledTimes(12);
  });

  it("uses the singular for one item", async () => {
    staffRequest.mockResolvedValue({});
    wrap(<Checkout ids={[1]} />);
    fireEvent.click(screen.getByRole("button", { name: "Stop self-checkout" }));
    fireEvent.click(await screen.findByRole("button", { name: "Stop" }));
    expect(await screen.findByText("1 of 1 item updated.")).toBeVisible();
  });
});
