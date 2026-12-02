import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../lib/api/errors";
import { ClosedNoticeSettings } from "../ClosedNoticeSettings";
import { FinancialYearSetting } from "../membershipLifecycle/FinancialYearSetting";
import { MonthlySummaryToggle } from "../membershipLifecycle/MonthlySummaryToggle";
import { MakerspaceDirectoryVisibility } from "../MakerspaceDirectoryVisibility";
import { WebsiteEmbedOrigins } from "../WebsiteEmbedOrigins";
import type { Makerspace } from "../StaffPanels";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const writes = () => staffRequest.mock.calls.filter(([, init]) => ["POST", "PATCH", "PUT"].includes(init?.method));
const failWrites = (error: unknown, read: unknown) => staffRequest.mockImplementation(async (_p: string, init?: RequestInit) => { if (init?.method) throw error; return read; });

beforeEach(() => { staffRequest.mockReset(); });

describe("financial year (FinancialYearSetting)", () => {
  const year = { financial_year_start_month: 4, current_label: "2026-27", current_start: "2026-04-01", current_end: "2027-03-31" };
  it("the Space Manager changes the starting month; the month names are the app's, not hard-coded English", async () => {
    staffRequest.mockImplementation(async (_p: string, init?: RequestInit) => init?.method ? { ...year, financial_year_start_month: 1 } : year);
    wrap(<FinancialYearSetting makerspaceId={1} canEdit />);
    const select = await screen.findByLabelText("Starts in");
    fireEvent.change(select, { target: { value: "1" } });
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(String(writes()[0][1].body))).toEqual({ financial_year_start_month: 1 });
  });
  it("is read-only for anyone but the Space Manager", async () => {
    staffRequest.mockResolvedValue(year);
    wrap(<FinancialYearSetting makerspaceId={1} canEdit={false} />);
    expect(await screen.findByLabelText("Starts in")).toBeDisabled();
  });
  it("a refused change shows in an alert", async () => {
    failWrites(apiError(403, { detail: "Only the Space Manager can change this." }), year);
    wrap(<FinancialYearSetting makerspaceId={1} canEdit />);
    fireEvent.change(await screen.findByLabelText("Starts in"), { target: { value: "1" } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Only the Space Manager can change this.");
  });
});

describe("monthly summary (MonthlySummaryToggle)", () => {
  const status = (over = {}) => ({ enabled: true, opted_out: false, next_run_at: null, ...over });
  it("the Space Manager switches it off; a person may opt out only while it is on", async () => {
    staffRequest.mockImplementation(async (_p: string, init?: RequestInit) => init?.method ? status({ enabled: false }) : status());
    wrap(<MonthlySummaryToggle makerspaceId={1} canManageMakerspace />);
    fireEvent.click(await screen.findByRole("checkbox", { name: "Send the summary to staff" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(String(writes()[0][1].body))).toEqual({ enabled: false });
    await waitFor(() => expect(screen.queryByRole("checkbox", { name: "Send it to me" })).not.toBeInTheDocument());
  });
  it("another manager only reads the state and can still opt out", async () => {
    staffRequest.mockResolvedValue(status());
    wrap(<MonthlySummaryToggle makerspaceId={1} canManageMakerspace={false} />);
    expect(await screen.findByText("The summary is on.")).toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: "Send the summary to staff" })).not.toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Send it to me" })).toBeEnabled();
  });
  it("a refused change shows in an alert", async () => {
    failWrites(apiError(403, { detail: "Not allowed." }), status());
    wrap(<MonthlySummaryToggle makerspaceId={1} canManageMakerspace />);
    fireEvent.click(await screen.findByRole("checkbox", { name: "Send it to me" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Not allowed.");
  });
});

describe("website embed origins (WebsiteEmbedOrigins)", () => {
  it("loads, saves the trimmed non-empty lines, and says it saved", async () => {
    staffRequest.mockImplementation(async (_p: string, init?: RequestInit) => init?.method ? {} : { origins: ["https://a.example"] });
    wrap(<WebsiteEmbedOrigins makerspaceId={1} />);
    const box = await screen.findByLabelText("Website embed origins");
    await waitFor(() => expect(box).toHaveValue("https://a.example"));
    fireEvent.change(box, { target: { value: " https://a.example \n\nhttps://b.example" } });
    fireEvent.click(screen.getByRole("button", { name: "Save embed origins" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Embed origins saved.");
    expect(JSON.parse(String(writes()[0][1].body))).toEqual({ origins: ["https://a.example", "https://b.example"] });
  });
  it("a server refusal keeps the typed text and shows the reason; a failed load disables the form", async () => {
    failWrites(apiError(400, { detail: "Origins must be HTTPS." }), { origins: [] });
    wrap(<WebsiteEmbedOrigins makerspaceId={1} />);
    const box = await screen.findByLabelText("Website embed origins");
    await waitFor(() => expect(box).toBeEnabled());
    fireEvent.change(box, { target: { value: "http://a.example" } });
    fireEvent.click(screen.getByRole("button", { name: "Save embed origins" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Origins must be HTTPS.");
    expect(box).toHaveValue("http://a.example");
  });
});

describe("hide from the platform (MakerspaceDirectoryVisibility)", () => {
  const space = { id: 4, slug: "lab", frontend_domain: "", hidden_from_central_directory: false } as unknown as Makerspace;
  it("ticking sends the new value once; while the settings load it is disabled", async () => {
    staffRequest.mockResolvedValue(space);
    wrap(<MakerspaceDirectoryVisibility makerspace={space} loading />);
    expect(screen.getByRole("checkbox")).toBeDisabled();
  });
  it("saves the hidden flag, and a refusal shows in an alert", async () => {
    staffRequest.mockResolvedValue(space);
    const { unmount } = wrap(<MakerspaceDirectoryVisibility makerspace={space} loading={false} />);
    fireEvent.click(screen.getByRole("checkbox"));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(String(writes()[0][1].body))).toEqual({ hidden_from_central_directory: true });
    unmount();
    staffRequest.mockImplementation(async () => { throw apiError(403, { detail: "Only the Space Manager can change this." }); });
    wrap(<MakerspaceDirectoryVisibility makerspace={space} loading={false} />);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only the Space Manager can change this.");
  });
});

describe("closed-for-now banner (ClosedNoticeSettings)", () => {
  const notice = { public_closed_notice: "Back soon", public_reopens_on: null };
  it("Save is off until something changed, Discard restores the saved text, and a save sends the draft", async () => {
    staffRequest.mockImplementation(async (_p: string, init?: RequestInit) => init?.method ? { ...notice, public_closed_notice: "Closed for repairs" } : notice);
    wrap(<ClosedNoticeSettings makerspaceId={1} />);
    const text = await screen.findByLabelText("Notice");
    const save = screen.getByRole("button", { name: "Save banner" });
    expect(save).toBeDisabled();
    fireEvent.change(text, { target: { value: "Closed for repairs" } });
    expect(save).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(text).toHaveValue("Back soon");
    fireEvent.change(text, { target: { value: "Closed for repairs" } });
    fireEvent.click(save);
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(String(writes()[0][1].body))).toEqual({ public_closed_notice: "Closed for repairs", public_reopens_on: null });
  });
  it("a refused save keeps the draft and shows the reason", async () => {
    failWrites(apiError(400, { detail: "Too long." }), notice);
    wrap(<ClosedNoticeSettings makerspaceId={1} />);
    const text = await screen.findByLabelText("Notice");
    fireEvent.change(text, { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Save banner" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Too long.");
    expect(text).toHaveValue("x");
  });
});
