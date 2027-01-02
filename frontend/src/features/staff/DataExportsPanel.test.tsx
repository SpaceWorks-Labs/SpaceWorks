import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { DataExportsPanel } from "./DataExportsPanel";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));

vi.mock("../../lib/api", () => ({ staffRequest }));

beforeEach(() => { staffRequest.mockReset(); });

function renderPanel(rows: object[] = []) {
  staffRequest.mockResolvedValue(rows);
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <DataExportsPanel makerspaceId={7} />
    </QueryClientProvider>,
  );
}

describe("DataExportsPanel", () => {
  it("tells staff limited to a unit why there is no export for them, and offers none (decision 2240)", async () => {
    staffRequest.mockRejectedValue(new StructuredApiError(403, { code: "unit_scope_forbids", detail: "server" }));
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><DataExportsPanel makerspaceId={7} /></QueryClientProvider>);
    expect(await screen.findByText(/A data export holds the records of the whole space, and your access is limited/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Request export" })).not.toBeInTheDocument();
  });

  it("shows the intentional username disclosure before the request action", async () => {
    renderPanel();

    // Open by default (restored): the disclosure is on screen without any click.
    expect(await screen.findByText(/A username can identify a person/)).toBeVisible();
    expect(screen.getByRole("button", { name: /Hide what's included/ })).toBeInTheDocument();
    expect(screen.getByText(/not a migration backup/i)).toBeVisible();
    expect(await screen.findByRole("button", { name: "Request export" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Request export" })).not.toHaveAttribute("aria-disabled");
  });

  it("labels expired jobs and offers a download only for the live job", async () => {
    const available = { status: "available", created_at: "2026-10-01T00:00:00Z", manifest: {} };
    renderPanel([
      { ...available, id: "old", expires_at: "2000-01-01T00:00:00Z" },
      { ...available, id: "live", expires_at: "2999-01-01T00:00:00Z" },
    ]);
    expect(await screen.findByText("Expired")).toBeVisible();
    expect(screen.getByText("Ready")).toBeVisible();
    expect(screen.getAllByRole("button", { name: "Download" })).toHaveLength(1);
  });

  it("requests only REDACTED fidelity", async () => {
    renderPanel();
    const request = await screen.findByRole("button", { name: "Request export" });
    await waitFor(() => { expect(request).toBeEnabled(); expect(request).not.toHaveAttribute("aria-disabled"); });
    fireEvent.click(request);

    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/makerspace/7/data-exports",
      { method: "POST", body: JSON.stringify({ fidelity: "REDACTED" }) },
    ));
  });
});
