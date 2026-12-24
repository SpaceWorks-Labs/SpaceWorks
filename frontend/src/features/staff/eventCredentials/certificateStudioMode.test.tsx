// CERT-STUDIO (decision 998): the certificate studio is the card engine in certificate mode. One page: no back, no side switch, no
// two-sided option, no copy-to-back. It gains the engine's panels (Fields, Brand, History), a preview with a real recipient and a
// print-ready export, all through the same routes the issue pipeline uses.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ staffRequest: vi.fn(), staffRequestBlob: vi.fn() }));
vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), ...api }));
vi.mock("../ImageUploader", () => ({ uploadPublicImage: vi.fn() }));

import { exportDraft, studioDocumentOf } from "./certificateStudioApi";
import { blankSide, certificateDocument, certificateStudioValues } from "./certificateLayout";
import { CertificateStudio, type CertificateHost } from "./CertificateStudio";
import type { CardDocument, Layer } from "../../../components/card-designer/cardTypes";
import type { PlannedRow } from "./issueApi";

const text = (extra: Partial<Layer> = {}): Layer => ({ id: "t1", kind: "text", name: "", x_mm: 20, y_mm: 60, w_mm: 200, h_mm: 20, rotation: 0, opacity: 100,
  locked: false, hidden: false, text: "{{recipient}}", font_family: "Outfit", font_weight: 600, font_size_pt: 24, align: "center", valign: "top",
  colour: "#142C2A", ...extra });
const draft = (): CardDocument => { const base = certificateDocument(blankSide()); return { ...base, front: { ...base.front, layers: [text()] } }; };
const kit = { makerspace_id: 7, makerspace_name: "Maker Hub", logo_url: null, revision: 2, colours: [{ label: "Space colour", hex: "#006E63" }], logos: [],
  fonts: ["Outfit"], saved_colours: [], heading_font: "", body_font: "", logo_colours: [] };
const row: PlannedRow = { subject_kind: "registration", subject_id: 5, kind: "attendance", award_id: null, result_revision_id: null, name: "Grace Hopper",
  kind_title: "Certificate of attendance" };
const host: CertificateHost = { eventId: 3, kind: "", artworkId: null, sampleName: "Priya Raman", currentRevision: 12,
  revisions: [{ id: 12, created_at: "2026-11-20T10:00:00Z" }, { id: 9, created_at: "2026-11-18T10:00:00Z" }] };
const assets = { upload: vi.fn(), load: vi.fn() };

function mount(extra: Partial<Parameters<typeof CertificateStudio>[0]> = {}, answer: (path: string) => unknown = () => undefined) {
  api.staffRequest.mockImplementation(async (path: string) => {
    const own = answer(path);
    if (own !== undefined) return own;
    if (path.includes("card-brand-kit")) return kit;
    if (path.includes("issue-plan/values")) return { values: { recipient: "Grace Hopper", first_name: "Grace", last_name: "Hopper", event: "Spring Open" } };
    if (path.includes("issue-plan/")) return { event_version: 1, recipients: [row], skipped: [], counts: { attendance: 1 } };
    return [];
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><CertificateStudio document={draft()} onChange={() => undefined} makerspaceId={7} assets={assets}
    values={certificateStudioValues("Priya Raman", "", {})} host={host} {...extra} /></QueryClientProvider>);
}
beforeEach(() => { api.staffRequest.mockReset(); api.staffRequestBlob.mockReset(); });

describe("certificate mode is one page", () => {
  it("has no side switch, no two-sided option, no add-a-back and no show-both controls", () => {
    mount();
    expect(screen.queryByRole("radiogroup", { name: "Side" })).toBeNull();
    expect(screen.queryByLabelText("Two-sided")).toBeNull();
    expect(screen.queryByRole("button", { name: /add a back/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /show both sides/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /copy to the back|mirror to the back/i })).toBeNull();
    expect(screen.getByLabelText(/Certificate page, 297 by 210 mm/)).toBeTruthy();
  });

  it("offers the engine's panels: Fields, Brand and History, but not the card artwork library", () => {
    mount();
    const rail = within(screen.getByRole("navigation", { name: "Tools" }));
    for (const name of ["Add", "Fields", "Layers", "Background", "Brand", "Page", "Checks", "History"]) expect(rail.getByRole("button", { name })).toBeTruthy();
    expect(rail.queryByRole("button", { name: "Library" })).toBeNull();
  });
});

describe("the engine panels in certificate mode", () => {
  it("lists the certificate's own fields, grouped, with the previewed values", () => {
    mount();
    fireEvent.click(screen.getByRole("button", { name: "Fields" }));
    expect(screen.getByText("Recipient")).toBeTruthy();
    expect(screen.getByText("Event and award")).toBeTruthy();
    expect(screen.getByText("Number and verification")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Recipient name/ })).toBeTruthy();
    expect(screen.queryByText("Programme answers")).toBeNull();
    expect(screen.queryByText(/Blood group/)).toBeNull();
  });

  it("reads the space's brand kit through the space route (a certificate has no card design)", async () => {
    mount();
    fireEvent.click(screen.getByRole("button", { name: "Brand" }));
    expect(await screen.findByRole("button", { name: "Make a logo" })).toBeTruthy();
    expect(api.staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/card-brand-kit");
    expect(api.staffRequest.mock.calls.some(([path]) => String(path).includes("/admin/card-designs/"))).toBe(false);
  });

  it("shows the saved revisions and loads one into the draft as an undoable change", async () => {
    const onChange = vi.fn();
    const earlier = { ...draft(), mono: true };
    mount({ onChange }, (path) => path.includes("revision=9") ? { id: 9, parameters: earlier, artwork_id: null } : undefined);
    fireEvent.click(screen.getByRole("button", { name: "History" }));
    expect(screen.getByText(/Revision 12/)).toBeTruthy();
    expect((screen.getAllByRole("button", { name: "Use this version" })[0] as HTMLButtonElement).disabled).toBe(true); // the current one
    fireEvent.click(screen.getAllByRole("button", { name: "Use this version" })[1]);
    // F-16: the shared confirm dialog, not window.confirm; nothing loads until it is confirmed.
    const confirm = await screen.findByRole("dialog", { name: "Load this revision?" });
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.click(within(confirm).getByRole("button", { name: "Load revision" }));
    await waitFor(() => expect(onChange).toHaveBeenCalled());
    expect((onChange.mock.calls[0][0] as CardDocument).mono).toBe(true);
    expect(api.staffRequest).toHaveBeenCalledWith("/admin/events/3/certificate-template/?revision=9");
  });
});

describe("preview with a real recipient", () => {
  it("lists the issue plan's recipients and asks the server for the chosen one's printed values", async () => {
    mount();
    fireEvent.click(screen.getByRole("button", { name: /Preview as: Sample recipient/ }));
    fireEvent.click(await screen.findByRole("button", { name: /Grace Hopper/ }));
    await waitFor(() => expect(api.staffRequest.mock.calls.some(([path]) => String(path).endsWith("issue-plan/values/"))).toBe(true));
    const call = api.staffRequest.mock.calls.find(([path]) => String(path).endsWith("issue-plan/values/"));
    expect(JSON.parse(call?.[1].body)).toEqual({ subject_kind: "registration", subject_id: 5, kind: "attendance", award_id: null, result_revision_id: null });
    expect(await screen.findByRole("button", { name: /Preview as: Grace Hopper/ })).toBeTruthy();
  });
});

describe("print-ready export of the draft", () => {
  it("posts the draft with the format, bleed and crop marks, and the chosen recipient", async () => {
    api.staffRequestBlob.mockResolvedValue(new Blob(["x"]));
    await exportDraft(3, { document: draft(), artworkId: null, kind: "winner", sampleName: "Priya", recipient: row }, { format: "pdf", bleedMm: 3, cropMarks: true });
    const [path, init] = api.staffRequestBlob.mock.calls[0];
    expect(path).toBe("/admin/events/3/certificate-template/preview.pdf");
    const body = JSON.parse(init.body);
    expect(body).toMatchObject({ format: "pdf", bleed_mm: 3, crop_marks: true, certificate_kind: "winner", sample_name: "Priya",
      recipient: { subject_id: 5, kind: "attendance" } });
    expect(body.parameters).toMatchObject({ version: 3, kind: "certificate", back_enabled: false });
  });

  it("sends no recipient for the sample", async () => {
    api.staffRequestBlob.mockResolvedValue(new Blob(["x"]));
    await exportDraft(3, { document: draft(), artworkId: 4, kind: "", sampleName: "", recipient: null }, { format: "png", bleedMm: 0, cropMarks: false });
    const body = JSON.parse(api.staffRequestBlob.mock.calls[0][1].body);
    expect(body).toMatchObject({ recipient: null, format: "png", artwork_id: 4 });
  });

  it("offers the exports in the File menu", () => {
    mount();
    fireEvent.click(screen.getByRole("button", { name: "File" }));
    for (const name of ["Print-ready PDF", "Print-ready PDF with bleed and crop marks", "PNG (300 dpi)", "PNG with bleed (300 dpi)"])
      expect(screen.getByRole("menuitem", { name })).toBeTruthy();
  });
});

describe("studioDocumentOf", () => {
  it("returns a v3 revision unchanged", () => {
    const document = draft();
    expect(studioDocumentOf({ id: 1, parameters: document, artwork_id: null, event_version: 1 })).toBe(document);
  });
});

describe("screens-06: typed values and checks in the certificate studio", () => {
  it("F1: a typed rotation stays with the layer it was typed for", () => {
    const onChange = vi.fn();
    const base = draft();
    mount({ document: { ...base, front: { ...base.front, layers: [text({ name: "First" }), text({ id: "t2", name: "Second", y_mm: 120 })] } }, onChange });
    const page = within(screen.getByLabelText(/Certificate page, 297 by 210 mm/));
    const choose = (name: RegExp) => { const node = page.getByRole("button", { name }); fireEvent.pointerDown(node); fireEvent.pointerUp(node); };
    choose(/First/);
    fireEvent.change(screen.getByRole("spinbutton", { name: /Rotation/ }), { target: { value: "45" } });
    choose(/Second/);
    fireEvent.blur(screen.getByRole("spinbutton", { name: /Rotation/ }));
    const saved = onChange.mock.calls.at(-1)?.[0] as CardDocument;
    expect(saved.front.layers.map((item) => item.rotation)).toEqual([45, 0]);
  });

  it("F11: the status line counts every problem the Checks panel lists", () => {
    const base = draft();
    mount({ document: { ...base, front: { ...base.front, layers: [text(), text({ id: "l1", kind: "logo", name: "Mark", text: "", source: "space", w_mm: 30, h_mm: 30 })] } } });
    fireEvent.click(within(screen.getByRole("navigation", { name: "Tools" })).getByRole("button", { name: /Checks/ }));
    const rows = within(screen.getByRole("list", { name: "Issues" })).getAllByRole("listitem")
      .filter((item) => !/^Note: /.test(item.textContent ?? "")); // notes are listed, not counted
    expect(rows.some((item) => /no alt text/.test(item.textContent ?? ""))).toBe(true);
    expect(screen.getByText(/check\(s\) to look at/)).toHaveTextContent(new RegExp(`^${rows.length} `));
  });
});
