import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { SheetPreviewDialog } from "../../features/cards/SheetPreviewDialog";
import type { CardDesign, CardTemplate } from "./cardTypes";
import { doc, layer } from "./designerFixtures.test";
import { HistoryPanel } from "./HistoryPanel";
import { NumberingPanel } from "./NumberingPanel";
import { StudioTemplates } from "./StudioTemplates";

const api = vi.hoisted(() => ({ staffRequest: vi.fn(), staffRequestBlob: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<typeof import("../../lib/api")>()), ...api }));

function wrap(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

const design = { id: 1, domain: "member_cards", name: "Default", revision: 5, document: doc([layer()]) } as unknown as CardDesign;
const body = (call: unknown[]) => JSON.parse(String((call[1] as RequestInit).body));

beforeEach(() => { api.staffRequest.mockReset(); api.staffRequestBlob.mockReset(); window.localStorage.setItem("spaceworks.card-studio-mode", "advanced"); });

describe("template gallery", () => {
  const template = (key: string, label: string, theme: "light" | "dark"): CardTemplate => ({ key, label, theme,
    document: doc([layer({ kind: "data_field", field: "name", text: "{{name}}", colour: theme === "dark" ? "#FFFFFF" : "#142C2A" })]) });

  it("switches light and dark and resets the draft to the chosen template", async () => {
    api.staffRequest.mockImplementation(async (path: string) => {
      if (path.endsWith("/templates")) {
        return [template("classic", "Classic", "light"), template("classic", "Classic", "dark"), template("bold", "Bold", "light"),
          template("bold", "Bold", "dark")];
      }
      if (path.endsWith("/reset")) return { ...design, revision: 6 };
      throw new Error(`unexpected ${path}`);
    });
    const onAdopt = vi.fn();
    wrap(<StudioTemplates design={{ ...design, has_unpublished_changes: true }} values={{ name: "Priya Raman" }} onAdopt={onAdopt} flush={async () => {}} revision={() => 5} />);
    fireEvent.click(screen.getByRole("button", { name: /templates/i }));
    expect(await screen.findByRole("img", { name: "Classic, light, front" })).toBeInTheDocument();
    expect(screen.queryByRole("img", { name: "Classic, dark, front" })).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: "Dark" }));
    expect(await screen.findByRole("img", { name: "Classic, dark, front" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Use Bold" }));
    expect(api.staffRequest.mock.calls.some(([path]) => String(path).endsWith("/reset"))).toBe(false);
    fireEvent.click(await screen.findByRole("button", { name: "Replace the draft" }));
    await waitFor(() => expect(onAdopt).toHaveBeenCalledWith(expect.objectContaining({ revision: 6 })));
    const reset = api.staffRequest.mock.calls.find((call) => String(call[0]).endsWith("/reset"))!;
    expect(reset[0]).toBe("/admin/card-designs/1/reset");
    expect(body(reset)).toEqual({ template: "bold", theme: "dark" });
  });
});

describe("version history", () => {
  const page = { count: 2, next: null, previous: null, results: [
    { revision: 5, created_at: "2026-11-05T10:00:00Z", created_by: "Asha", is_current: true, is_published: false, review: "", layers: 3 },
    { revision: 3, created_at: "2026-11-01T10:00:00Z", created_by: "Bo", is_current: false, is_published: true, review: "approved", layers: 2 },
  ] };
  function mockHistory(restore: () => unknown) {
    api.staffRequest.mockImplementation(async (path: string) => {
      if (path.includes("/revisions?page=")) return page;
      if (path.endsWith("/revisions/3")) return { ...page.results[1], document: doc([layer()]) };
      if (path.endsWith("/revisions/3/restore")) return restore();
      throw new Error(`unexpected ${path}`);
    });
  }

  it("restores with compare-and-swap on the current revision and adopts the result", async () => {
    mockHistory(() => ({ ...design, revision: 7 }));
    const prepare = vi.fn(async () => 5);
    const onRestored = vi.fn();
    wrap(<HistoryPanel designId={1} currentRevision={5} canEdit values={{ name: "Priya" }} prepare={prepare} onRestored={onRestored} onReload={vi.fn()} />);
    const row = await screen.findByRole("button", { name: /version 3/i });
    expect(within(row).getByText("Published")).toBeInTheDocument();
    expect(within(screen.getByRole("button", { name: /version 5/i })).getByText("Current")).toBeInTheDocument();
    fireEvent.click(row);
    expect(await screen.findByRole("img", { name: "Version 3, front" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Restore this version" }));
    fireEvent.click(await screen.findByRole("button", { name: "Restore as a draft" }));
    await waitFor(() => expect(onRestored).toHaveBeenCalledWith(expect.objectContaining({ revision: 7 })));
    const call = api.staffRequest.mock.calls.find((item) => String(item[0]).endsWith("/restore"))!;
    expect(body(call)).toEqual({ revision: 5 });
    expect(prepare).toHaveBeenCalled();
    expect(await screen.findByText(/version 3 is now your draft/i)).toBeInTheDocument();
  });

  it("shows the conflict message and offers to load the other version on 409", async () => {
    mockHistory(() => { throw new StructuredApiError(409, { detail: "Changed" }); });
    const onReload = vi.fn();
    wrap(<HistoryPanel designId={1} currentRevision={5} canEdit values={{ name: "Priya" }} prepare={async () => 5} onRestored={vi.fn()} onReload={onReload} />);
    fireEvent.click(await screen.findByRole("button", { name: /version 3/i }));
    await screen.findByRole("img", { name: "Version 3, front" });
    fireEvent.click(screen.getByRole("button", { name: "Restore this version" }));
    fireEvent.click(await screen.findByRole("button", { name: "Restore as a draft" }));
    expect(await screen.findByText(/someone else saved this design/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Load their version" }));
    expect(onReload).toHaveBeenCalled();
  });

  it("hides restore for people who cannot edit", async () => {
    mockHistory(() => design);
    wrap(<HistoryPanel designId={1} currentRevision={5} canEdit={false} values={{}} prepare={async () => 5} onRestored={vi.fn()} onReload={vi.fn()} />);
    fireEvent.click(await screen.findByRole("button", { name: /version 3/i }));
    await screen.findByRole("img", { name: "Version 3, front" });
    expect(screen.queryByRole("button", { name: "Restore this version" })).toBeNull();
  });
});


it("compares revisions from later pages with the design's current revision", async () => {
  const latest = { revision: 5, created_at: "2026-11-05T10:00:00Z", created_by: "Asha", is_current: true, is_published: false, review: "", layers: 3 };
  const older = { ...latest, revision: 3, is_current: false };
  api.staffRequest.mockImplementation(async (path: string) => {
    if (path.includes("/revisions?page=1")) return { count: 26, next: "2", previous: null, results: [latest] };
    if (path.includes("/revisions?page=2")) return { count: 26, next: null, previous: "1", results: [older] };
    if (path.endsWith("/revisions/3")) return { ...older, document: doc([layer()]) };
    throw new Error(`unexpected ${path}`);
  });
  wrap(<HistoryPanel designId={1} currentRevision={5} canEdit={false} values={{}} prepare={async () => 5} onRestored={vi.fn()} onReload={vi.fn()} />);
  fireEvent.click(await screen.findByRole("button", { name: "Next" }));
  fireEvent.click(await screen.findByRole("button", { name: /version 3/i }));
  expect(screen.getByRole("button", { name: "Compare with the current version" })).toBeVisible();
});

it("lists space template summaries without requesting a document for every card", async () => {
  const rows = Array.from({ length: 30 }, (_, index) => ({ source: "space", id: index + 10, name: `Template ${index + 1}` }));
  api.staffRequest.mockImplementation(async (path: string) => {
    if (path.endsWith("/templates")) return [];
    if (path === "/admin/makerspaces/1/card-templates?kind=card&source=space&page=1") return { count: 30, next: "/next", previous: null, results: rows.slice(0, 24) };
    throw new Error(`unexpected ${path}`);
  });
  wrap(<StudioTemplates design={design} makerspaceId={1} values={{ name: "Asha" }} open
    onAdopt={vi.fn()} flush={async () => {}} revision={() => 5} />);
  fireEvent.click(screen.getByRole("radio", { name: "This space" }));
  expect(await screen.findByRole("button", { name: "Use Template 1" })).toBeVisible();
  expect(screen.getAllByRole("button", { name: /^Use Template / })).toHaveLength(24);
  expect(api.staffRequest.mock.calls.filter(([path]) => String(path).startsWith("/admin/card-templates/"))).toHaveLength(0);
});

it("shows the prefix of a live numbering scheme with no pattern", async () => {
  // The server issues no numbers from a prefix alone (an empty pattern is "no scheme"), so nothing claims to be live;
  // with a pattern the prefix fills its {PREFIX} token.
  api.staffRequest.mockResolvedValue({ default: { prefix: "DEMO", pattern: "", draft_prefix: "DEMO", draft_pattern: "",
    title_id: null, published_at: "2026-12-01T00:00:00Z", pending: false, preview: [] }, titles: [] });
  const view = wrap(<NumberingPanel makerspaceId={1} titleId={null} canEdit={false} />);
  expect(await screen.findByRole("textbox", { name: "Prefix" })).toHaveValue("DEMO");
  expect(screen.queryByText(/^Live now:/)).not.toBeInTheDocument();
  view.unmount();
  api.staffRequest.mockResolvedValue({ default: { prefix: "DEMO", pattern: "{PREFIX}{SEQ:3}", draft_prefix: "DEMO", draft_pattern: "{PREFIX}{SEQ:3}",
    title_id: null, published_at: "2026-12-01T00:00:00Z", pending: false, preview: [] }, titles: [] });
  wrap(<NumberingPanel makerspaceId={1} titleId={null} canEdit={false} />);
  expect(await screen.findByText("Live now: DEMO{SEQ:3}")).toBeVisible();
});

describe("sheet preview", () => {
  it("previews with the chosen paper and queues the print job with the same settings", async () => {
    api.staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path.endsWith("/preview")) {
        const sent = JSON.parse(String(init?.body));
        return { total: 23, per_page: 10, sheets: 3, paper: sent.paper, order: sent.order, front: "data:image/png;base64,AA",
          back: "data:image/png;base64,AA", mixed_sizes: true };
      }
      if (path === "/jobs") return { id: 9 };
      throw new Error(`unexpected ${path}`);
    });
    const onClose = vi.fn();
    wrap(<SheetPreviewDialog open onClose={onClose} previewPath="/jobs/preview" jobsPath="/jobs" filter={{ status: "active", card_ids: [4, 5] }} />);
    expect(await screen.findByText(/23 cards on 3 sheets \(\+ 3 backs\)/)).toBeInTheDocument();
    expect(screen.getByText(/different card size/)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /first A4 sheet of card fronts/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "Letter" }));
    await screen.findByRole("img", { name: /first Letter sheet/ });
    const previews = api.staffRequest.mock.calls.filter((call) => String(call[0]).endsWith("/preview"));
    expect(body(previews[previews.length - 1])).toEqual({ status: "active", card_ids: [4, 5], paper: "letter", order: "duplex", crop_marks: true });
    fireEvent.click(screen.getByRole("button", { name: "Start print job" }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    const job = api.staffRequest.mock.calls.find((call) => call[0] === "/jobs")!;
    expect(body(job)).toEqual({ kind: "bulk_sheet", status: "active", card_ids: [4, 5], paper: "letter", order: "duplex", crop_marks: true });
  });

  it("shows an error with a retry", async () => {
    api.staffRequest.mockRejectedValue(new Error("Too many previews"));
    wrap(<SheetPreviewDialog open onClose={vi.fn()} previewPath="/jobs/preview" jobsPath="/jobs" filter={{}} />);
    expect(await screen.findByText(/couldn.t load sheet preview/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start print job" })).toBeDisabled();
  });
});

it("offers the circle preview inside the logo crop dialog", async () => {
  const { LogoUpload } = await import("./LogoUpload");
  const originalCreate = URL.createObjectURL;
  const originalRevoke = URL.revokeObjectURL;
  URL.createObjectURL = vi.fn(() => "blob:logo");
  URL.revokeObjectURL = vi.fn();
  const view = wrap(<LogoUpload designId={design.id} makerspaceId={2} />);
  try {
    fireEvent.change(screen.getByLabelText("Upload a logo"), { target: { files: [new File(["img"], "logo.png", { type: "image/png" })] } });
    const dialog = screen.getByRole("dialog", { name: "Crop picture" });
    const preview = within(dialog).getByRole("checkbox", { name: "Preview as a circle" });
    expect(preview).not.toBeChecked();
    fireEvent.click(preview);
    expect(preview).toBeChecked();
    expect(within(dialog).getByText("The circle only previews the shape. The saved picture stays square.")).toBeVisible();
  } finally {
    view.unmount();
    URL.createObjectURL = originalCreate;
    URL.revokeObjectURL = originalRevoke;
  }
});

it("retries a failed exact preview and names the rendered face", async () => {
  const { PreviewAsControl } = await import("./PreviewAsControl");
  const originalCreate = URL.createObjectURL;
  const originalRevoke = URL.revokeObjectURL;
  URL.createObjectURL = vi.fn(() => "blob:preview");
  URL.revokeObjectURL = vi.fn();
  api.staffRequestBlob.mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Preview rendering failed." }))
    .mockResolvedValueOnce(new Blob(["PNG"]));
  const view = wrap(<PreviewAsControl design={design} document={doc([])} person={{ kind: "short" }} onPerson={vi.fn()} />);
  try {
    fireEvent.click(screen.getByRole("button", { name: "Exact preview" }));
    const dialog = screen.getByRole("dialog", { name: "Exact preview" });
    expect(await within(dialog).findByText("Couldn't load preview. Try again.")).toBeVisible();
    fireEvent.click(within(dialog).getByRole("button", { name: "Retry" }));
    expect(await within(dialog).findByAltText("The front of the card as it will print for Priya Raman (sample)")).toBeVisible();
  } finally {
    view.unmount();
    URL.createObjectURL = originalCreate;
    URL.revokeObjectURL = originalRevoke;
  }
});

it("renders checks with exact singular copy and a named keyboard target", async () => {
  const { PreflightPanel } = await import("./PreflightPanel");
  const select = vi.fn();
  wrap(<PreflightPanel issues={[{ id: "issue", severity: "error", side: "front", layerId: "qr", message: "The QR needs more space." }]} onPick={select} />);
  expect(screen.getByText("1 issue to fix before publishing.")).toBeVisible();
  const issue = screen.getByRole("button", { name: "Must fix: The QR needs more space." });
  expect(issue).toHaveAccessibleDescription("Select the layer.");
  fireEvent.click(issue);
  expect(select).toHaveBeenCalledExactlyOnceWith("front", "qr");
});

it("retries a version comparison read without retrying a version refusal", async () => {
  const { VersionCompare } = await import("./VersionCompare");
  let olderCalls = 0;
  api.staffRequest.mockImplementation(async (path: string) => {
    if (path.endsWith("/3")) {
      olderCalls += 1;
      if (olderCalls === 1) throw new StructuredApiError(503, { code: "service_unavailable", detail: "Version unavailable." });
      return { revision: 3, document: doc([]) };
    }
    throw new StructuredApiError(403, { code: "permission_denied", detail: "You cannot see version 5." });
  });
  wrap(<VersionCompare designId={design.id} older={3} newer={5} values={{ name: "Priya" }} onClose={vi.fn()} />);
  expect(await screen.findByText("Couldn't load these versions. Try again.")).toBeVisible();
  expect(await screen.findByText("You cannot see version 5.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument());
  expect(api.staffRequest.mock.calls.filter(([path]) => path === "/admin/card-designs/1/revisions/5")).toHaveLength(1);
  expect(olderCalls).toBe(2);
});


