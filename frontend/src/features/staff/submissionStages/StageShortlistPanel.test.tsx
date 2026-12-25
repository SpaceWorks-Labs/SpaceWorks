import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { BLANK_RULES } from "./stageDraft";
import { publishWarning, StageShortlistPanel } from "./StageShortlistPanel";
import type { Shortlist } from "./types";
import { activatePseudoLocale } from "../../../test/pseudoLocale";

vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), staffRequest: vi.fn() }));

const shortlist: Shortlist = { stage_id: 7, label: "Shortlist", pending_triage: 0, candidates: 5, email_enabled: false,
  stage_entries: [{ submission_id: 1, team_id: 11, team_name: "Arm crew", snapshot_id: 21, triage: "eligible", submitted_at: null },
    { submission_id: 2, team_id: 12, team_name: "Plant crew", snapshot_id: 22, triage: "eligible", submitted_at: null }],
  current: { id: 3, selection: "manual", top_n: null, source_round_id: null, created_at: "2026-11-01T00:00:00Z", published_at: null,
    entries: [{ submission_id: 1, team_id: 11, snapshot_id: 21, title: "Robot arm", source_rank: null },
      { submission_id: 2, team_id: 12, snapshot_id: 22, title: "Plant bot", source_rank: null }] }, allowed_actions: ["apply", "publish"] };

describe("stage shortlist (S11)", () => {
  it("warns how many teams will not be told when the email is off", () => {
    expect(publishWarning({ not_shortlisted: 3, email_enabled: false })).toBe("3 teams will NOT be told by email that they were not shortlisted.");
    expect(publishWarning({ not_shortlisted: 1, email_enabled: false })).toMatch(/^1 team will NOT/);
    expect(publishWarning({ not_shortlisted: 3, email_enabled: true })).toBe("");
  });

  it("shows the warning and the inline email switch in the publish confirmation", async () => {
    vi.mocked(staffRequest).mockReset().mockImplementation(async path => {
      if (String(path).includes("/shortlist/")) return shortlist as never;
      if (String(path).includes("programme-options")) return { version: 2, shortlist_email: false } as never;
      return { count: 0, next: null, previous: null, results: [] } as never;
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><StageShortlistPanel eventId={42}
      stage={{ ...BLANK_RULES, id: 7, position: 1, version: 1, name: "Idea", shortlist_after: true }} /></QueryClientProvider>);
    expect(await screen.findByText("Robot arm")).toBeTruthy();
    expect(await screen.findByLabelText("Email teams their shortlist result when published")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Publish the shortlist" }));
    expect(await screen.findByText(/3 teams will NOT be told/)).toBeTruthy();
    client.clear();
  });

  it("promotes the next team in place of a withdrawn shortlisted team (S12)", async () => {
    const published: Shortlist = { ...shortlist, stage_entries: shortlist.stage_entries.slice(0, 1), allowed_actions: ["promote"],
      current: { ...shortlist.current!, selection: "top_n", source_round_id: 5, published_at: "2026-11-02T00:00:00Z" } };
    vi.mocked(staffRequest).mockReset().mockImplementation(async path => {
      if (String(path).includes("/shortlist/")) return published as never;
      if (String(path).includes("programme-options")) return { version: 2 } as never;
      return { count: 0, next: null, previous: null, results: [] } as never;
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><StageShortlistPanel eventId={42}
      stage={{ ...BLANK_RULES, id: 7, position: 1, version: 1, name: "Idea", shortlist_after: true }} /></QueryClientProvider>);
    fireEvent.change(await screen.findByLabelText("Withdrawn shortlisted team"), { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "Promote next team" }));
    fireEvent.click(await screen.findByRole("button", { name: "Promote and publish" }));
    await waitFor(() => expect(vi.mocked(staffRequest).mock.calls.some(([path]) => String(path).endsWith("/shortlist/promote/"))).toBe(true));
    const [, options] = vi.mocked(staffRequest).mock.calls.find(([path]) => String(path).endsWith("/shortlist/promote/"))!;
    const body = JSON.parse(String(options?.body));
    expect(body).toMatchObject({ withdrawn_submission_id: 2 });
    expect(options?.headers).toHaveProperty("Idempotency-Key", body.operation_id);
    client.clear();
  });

  it("names the promoted teams whose entry fee was already refunded (B04-F8)", async () => {
    const published: Shortlist = { ...shortlist, stage_entries: shortlist.stage_entries.slice(0, 1), allowed_actions: ["promote"],
      current: { ...shortlist.current!, selection: "top_n", source_round_id: 5, published_at: "2026-11-02T00:00:00Z" } };
    const promoted = { ...published, fee_refunded_submission_ids: [1] };
    mountWith(path => path.endsWith("/promote/") ? promoted : path.includes("/shortlist/") ? published : undefined);
    fireEvent.change(await screen.findByLabelText("Withdrawn shortlisted team"), { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "Promote next team" }));
    fireEvent.click(await screen.findByRole("button", { name: "Promote and publish" }));
    expect(await screen.findByText(/moved on without paying it: Robot arm/)).toBeTruthy();
  });

  it("offers a finished judging round from the second page of rounds (screens-03-r2b F3)", async () => {
    const round = (id: number, key: string) => ({ id, key, state: "finalized", submission_stage_id: 7 });
    mountWith(path => path.endsWith("/judging-rounds/?page=2") ? { count: 25, next: null, previous: null, results: [round(25, "Final round")] }
      : path.includes("/judging-rounds/") ? { count: 25, next: "more", previous: null, results: [round(1, "First round")] }
        : path.includes("/shortlist/") ? shortlist : undefined);
    expect(await screen.findByRole("option", { name: "Final round" })).toBeTruthy();
    expect(screen.getByRole("option", { name: "First round" })).toBeTruthy();
  });

  const mountWith = (answer: (path: string, init?: RequestInit) => unknown) => {
    vi.mocked(staffRequest).mockReset().mockImplementation(async (path, init) => {
      const own = answer(String(path), init); if (own !== undefined) return own as never;
      if (String(path).includes("programme-options")) return { version: 2 } as never;
      return { count: 0, next: null, previous: null, results: [] } as never;
    });
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><StageShortlistPanel eventId={42}
      stage={{ ...BLANK_RULES, id: 7, position: 1, version: 1, name: "Idea", shortlist_after: true }} /></QueryClientProvider>);
  };

  it("drops the preview when the choice changes (F13)", async () => {
    mountWith(path => path.endsWith("/preview/") ? { entries: [{}], candidates: 2, tied_at_cutoff: false, fingerprint: "f" } : path.includes("/shortlist/") ? shortlist : undefined);
    fireEvent.click(await screen.findByRole("checkbox", { name: "Arm crew" }));
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    expect(await screen.findByText("1 of 2 eligible teams continue.")).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: "Plant crew" }));
    await waitFor(() => expect(screen.queryByText("1 of 2 eligible teams continue.")).toBeNull());
  });

  it("shows a refused publish inside the dialog (F14) and asks before marking everyone eligible (F16)", async () => {
    const waiting = { ...shortlist, pending_triage: 1, stage_entries: [{ ...shortlist.stage_entries[0], triage: "pending" }] };
    mountWith((path, init) => { if (init?.method === "POST") throw new Error("The next stage is open."); return path.includes("/shortlist/") ? waiting : undefined; });
    fireEvent.click(await screen.findByRole("button", { name: "Mark 1 pending as eligible" }));
    expect(vi.mocked(staffRequest).mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    fireEvent.click(screen.getByRole("button", { name: "Publish the shortlist" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Publish" }));
    expect(await within(screen.getByRole("dialog")).findByText("The next stage is open.")).toBeTruthy();
  });
  it("r2 F8: marking everyone eligible stores the fixed English reason whatever language staff use", async () => {
    const deactivate = activatePseudoLocale(["Bulk-marked eligible before the shortlist."]);
    try {
      const waiting = { ...shortlist, pending_triage: 1, stage_entries: [{ ...shortlist.stage_entries[0], triage: "pending" }] };
      mountWith((path, init) => init?.method === "POST" ? {} : path.includes("/shortlist/") ? waiting : undefined);
      fireEvent.click(await screen.findByRole("button", { name: "Mark 1 pending as eligible" }));
      fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Mark as eligible" }));
      await waitFor(() => expect(vi.mocked(staffRequest).mock.calls.some(([, init]) => init?.method === "POST"
        && JSON.parse(String(init.body)).reason === "Bulk-marked eligible before the shortlist.")).toBe(true));
    } finally { deactivate(); }
  });
});
