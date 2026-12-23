import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { EvidenceRetentionPanel } from "./EvidenceRetentionPanel";


const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));

vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return { ...actual, staffRequest };
});

const policy = {
  makerspace_id: 7,
  platform_default_days: 365,
  override_days: null,
  effective_days: 365,
  object_expiry_enabled: false,
  abandoned_upload_cleanup_enabled: false,
  abandoned_upload_platform_default_days: 7,
  abandoned_upload_override_days: null,
  abandoned_upload_effective_days: 7,
  abandoned_upload_global_enabled: false,
};

function renderPanel() {
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path.endsWith("/preview")) {
      const days = JSON.parse(String(init?.body)).object_retention_days ?? 365;
      return {
        as_of: "2026-09-02T10:00:00Z",
        policy_days: days,
        cutoff: "2025-09-02T10:00:00Z",
        object_candidates: days === 90 ? 24 : 4,
        // P6-F10: 2,000,000 bytes is 2 MB (decimal); the old 2^20 divisor read it as 1.9 MB.
        candidate_bytes: 2_000_000,
        has_more: false,
        abandoned_upload_cutoff: "2026-08-26T10:00:00Z",
        abandoned_upload_candidates: 3,
        abandoned_upload_candidate_bytes: 0,
        abandoned_upload_has_more: false,
        late_write_receipts: 2,
        late_write_receipts_due: 1,
      };
    }
    if (init?.method === "PATCH") {
      return { ...policy, override_days: 90, effective_days: 90 };
    }
    return policy;
  });
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <EvidenceRetentionPanel makerspaceId={7} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  staffRequest.mockReset();
});

describe("EvidenceRetentionPanel", () => {
  it("shows inherited disabled state and the object-only expiry warning", async () => {
    renderPanel();

    expect(await screen.findByText(/Inherited platform default: 365 days/i)).toBeVisible();
    expect(screen.getByText(/Automatic expiry is disabled/i)).toBeVisible();
    expect(screen.getAllByText(/Attached evidence rows are immutable and are never deleted/i)[0]).toBeVisible();
    expect(screen.queryByText(/Photo metadata and audit history remain immutable/i)).toBeNull();
    expect(await screen.findByText(/4 photo objects \(2 MB\)/i)).toBeVisible();
  });

  it("does not allow shortening if the server returns a preview for a different window", async () => {
    renderPanel();
    const baseline = staffRequest.getMockImplementation()!;
    staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
      const result = await baseline(path, init);
      return path.endsWith("/preview") ? { ...result, policy_days: 365 } : result;
    });
    fireEvent.change(await screen.findByRole("spinbutton", { name: "Retention days" }), { target: { value: "30" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("The impact of the shorter window could not be verified.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Shorten retention" })).toBeNull();
    expect(staffRequest.mock.calls.some(([, init]) => init?.method === "PATCH")).toBe(false);
  });

  it("previews the shorter draft and sends the numeric tenant override only after confirmation", async () => {
    renderPanel();
    const input = await screen.findByRole("spinbutton", { name: "Retention days" });
    fireEvent.change(input, { target: { value: "90" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    const dialog = await screen.findByRole("dialog", { name: "Shorten photo retention?" });
    expect(within(dialog).getByText(/24 photo objects \(2 MB\)/)).toBeVisible();
    expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/evidence-retention/preview", {
      method: "POST", body: JSON.stringify({ limit: 100, object_retention_days: 90 }),
    });
    expect(staffRequest.mock.calls.some(([, init]) => init?.method === "PATCH")).toBe(false);
    fireEvent.click(within(dialog).getByRole("button", { name: "Shorten retention" }));

    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/makerspaces/7/evidence-retention",
      { method: "PATCH", body: JSON.stringify({ object_retention_days: 90 }) },
    ));
  });
});

describe("EvidenceRetentionPanel abandoned uploads", () => {
  it("shows the separate default-off cleanup, its global state and the receipt backlog", async () => {
    renderPanel();

    expect(await screen.findByText(/switched off for this deployment/i)).toBeVisible();
    expect(screen.getByRole("checkbox", { name: /never-used uploads/i })).not.toBeChecked();
    expect(screen.getByText(/legacy\) are\s+never eligible/i)).toBeVisible();
    expect(await screen.findByText(/3 never-used uploads are eligible/i)).toBeVisible();
    expect(screen.getByText(/Late-write receipts: 2 \(1 due\)/i)).toBeVisible();
  });

  it("sends exact partial payloads for opt-in and age", async () => {
    renderPanel();
    fireEvent.click(await screen.findByRole("checkbox", { name: /never-used uploads/i }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/makerspaces/7/evidence-retention",
      { method: "PATCH", body: JSON.stringify({ abandoned_upload_cleanup_enabled: true }) },
    ));
    const input = screen.getByRole("spinbutton", { name: /Abandoned upload age/i });
    fireEvent.change(input, { target: { value: "14" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/makerspaces/7/evidence-retention",
      { method: "PATCH", body: JSON.stringify({ abandoned_upload_retention_days: 14 }) },
    ));
  });
});
