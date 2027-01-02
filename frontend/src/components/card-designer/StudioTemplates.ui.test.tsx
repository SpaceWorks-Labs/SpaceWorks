import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, staffRequestBlob, StructuredApiError } from "../../lib/api";
import type { CardDesign } from "./cardTypes";
import { DesignToolbar } from "./DesignToolbar";
import { doc } from "./designerFixtures.test";
import { StudioTemplates } from "./StudioTemplates";

vi.mock("../../lib/api", async (original) => ({ ...await original<typeof import("../../lib/api")>(),
  staffRequest: vi.fn(), staffRequestBlob: vi.fn() }));
vi.mock("./PreviewAsControl", () => ({ PreviewAsControl: () => null }));

const request = vi.mocked(staffRequest);
const requestBlob = vi.mocked(staffRequestBlob);
const document = doc([], [], { version: 3 });
const design = { id: 9, revision: 5, name: "Member ID", document } as CardDesign;
const item = { id: 7, kind: "card", source: "space", name: "Workshop ID" };
const applyPath = "/admin/card-designs/9/apply-template";

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return { client, ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>) };
}
beforeEach(() => { request.mockReset(); requestBlob.mockReset(); });

it.each([
  [503, "service_unavailable", { detail: "Templates are unavailable." }, "Templates are unavailable."],
  [409, "card_design_conflict", { revision: ["A different revision was saved."] }, "Someone else saved this design."],
  [409, undefined, { revision: "A different revision was saved." }, "Someone else saved this design."],
] as const)("prints the %s %s apply-template error inside the modal", async (status, code, body, message) => {
  request.mockImplementation(async (path) => {
    if (path === "/admin/makerspaces/2/card-templates?kind=card&source=space&page=1") return { count: 1, next: null, previous: null, results: [item] };
    if (path === "/admin/card-templates/7") return { ...item, document };
    if (path === applyPath) throw new StructuredApiError(status, code ? { ...body, code } : body);
    if (path === "/admin/card-designs/9/templates") return [];
    throw new Error("Unexpected path " + path);
  });
  let finishFlush!: () => void;
  const flush = () => new Promise<void>((resolve) => { finishFlush = resolve; });
  const adopt = vi.fn();
  const { client } = mount(<StudioTemplates design={design} makerspaceId={2} kind="card" values={{ name: "Priya" }}
    revision={() => 5} flush={flush} onAdopt={adopt} open />);
  fireEvent.click(screen.getByRole("radio", { name: "This space" }));
  const dialog = screen.getByRole("dialog", { name: "Templates" });
  fireEvent.click(await within(dialog).findByRole("button", { name: "Use Workshop ID" }));
  expect(within(dialog).getByRole("button", { name: "Import a template file" })).toBeDisabled();
  expect(within(dialog).getByRole("button", { name: "Close dialog" })).toBeDisabled();
  finishFlush();
  expect(await within(dialog).findByText(message)).toBeVisible();
  if (status === 409) expect(within(dialog).getByText("Reload to see their changes.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(request).toHaveBeenCalledWith(applyPath, { method: "POST", body: JSON.stringify({ template: 7, expected_revision: 5, keep_fields: true }) });
  expect(adopt).not.toHaveBeenCalled();
});

it("disables file actions during a print and shows progress", async () => {
  let rejectPrint!: (error: unknown) => void;
  requestBlob.mockImplementationOnce(() => new Promise((_resolve, reject) => { rejectPrint = reject; }));
  mount(<DesignToolbar design={design} document={document} view={{ side: "front", showGrid: false, gridMm: 1 }}
    onAdopt={vi.fn()} history={{ undo: vi.fn(), redo: vi.fn(), canUndo: true, canRedo: true }} canEdit
    flush={async () => undefined} person={{ kind: "short" }} onPerson={vi.fn()} zoom="fit" onZoom={vi.fn()}
    checks={{ count: 0, errors: 0 }} onShowChecks={vi.fn()} onShortcuts={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Test print" }));
  expect(screen.getByText("Preparing the file…")).toHaveAttribute("role", "status");
  fireEvent.click(screen.getByRole("button", { name: "File" }));
  const menu = screen.getByRole("menu", { name: "File" });
  for (const name of ["Print-ready PDF (bleed and crop marks)", "Print-ready PNG (300 dpi, bleed)",
    "Download the design file", "Import a design file", "Calibration sheet, A4 paper"]) {
    const action = within(menu).getByRole("menuitem", { name });
    expect(action).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(action);
  }
  expect(request).not.toHaveBeenCalled();
  expect(requestBlob).toHaveBeenCalledTimes(1);
  rejectPrint(new StructuredApiError(503, { code: "service_unavailable", detail: "Print rendering is unavailable." }));
  expect(await screen.findByText("Print rendering is unavailable.")).toBeVisible();
  await waitFor(() => expect(screen.getByRole("button", { name: "Test print" })).toBeEnabled());
});
