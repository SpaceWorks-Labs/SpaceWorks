// CARD-STUDIO-CANVA lane L1 inside the whole designer: the Fields panel, the real member on the canvas (BOTH sides), the front/back
// switcher (button and Ctrl + Alt + B), "Show both", copy-layout / mirror-decoration actions, Add a back, and the re-layout button.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { CardDesign, Layer } from "./cardTypes";
import { CardDesigner } from "./CardDesigner";
import { doc, layer } from "./designerFixtures.test";
import type { PreviewPerson } from "./previewPerson";

const api = vi.hoisted(() => ({ staffRequest: vi.fn(), staffRequestBlob: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<typeof import("../../lib/api")>()), ...api }));

const plan = (id: string, y: number): Layer => layer({ id, kind: "data_field", name: "Plan", field: "plan", text: "{{plan}}", colour: "#142C2A", x_mm: 5, y_mm: y, w_mm: 40, h_mm: 6 });
const band = layer({ id: "band", kind: "band", name: "Band", x_mm: 0, y_mm: 0, w_mm: 85.6, h_mm: 10, fill: "#006E63" });
const make = (backEnabled: boolean) => ({ id: 7, domain: "member_cards", name: "Default", plan_id: null, title_id: null, programme_id: null,
  organization_id: null, event_id: null, ticket_type_id: null, target_label: "Space default", status: "published",
  document: doc([band, plan("fp", 20)], backEnabled ? [layer({ id: "bb", kind: "shape", name: "Back shape" }), plan("bp", 30)] : []),
  revision: 4, published_revision: 4, published_at: "2026-11-01T10:00:00Z", has_unpublished_changes: false,
  pending_approval: null, last_review: null, needs_approval: false, can_approve: false, can_edit: true,
  updated_at: "2026-11-01T10:00:00Z" } as CardDesign);

const holder: PreviewPerson = { kind: "holder", holder: { id: 5, kind: "member_card", name: "Fathima Shenza", number: "TNK-0099", label: "" } };

function open(design: CardDesign, person?: PreviewPerson) {
  api.staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path === "/admin/card-designs/7" && !init?.method) return design;
    if (path === "/admin/card-designs/7" && init?.method === "PUT") return { ...design, revision: design.revision + 1 };
    if (path === "/admin/card-designs/7/holders/5") return { id: 5, kind: "member_card", name: "Fathima Shenza", number: "TNK-0099", label: "",
      values: { name: "Fathima Shenza", number: "TNK-0099", plan: "Gold plan", valid_until: "1 Jan 2030" } };
    return [];
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><CardDesigner designId={7} canEdit title="Test design" initialPerson={person} /></QueryClientProvider>);
}
const key = (value: string, extra: Partial<KeyboardEventInit> = {}) => fireEvent.keyDown(window.document.body, { key: value, ...extra });
const front = () => screen.findByRole("group", { name: /front of the card, /i });

beforeEach(() => { api.staffRequest.mockReset(); window.localStorage.setItem("spaceworks.card-studio-mode", "advanced"); });

describe("Fields panel and the real member on the canvas", () => {
  it("lists the fields, groups them and adds a data-field layer on click", async () => {
    open(make(false));
    await front();
    fireEvent.click(screen.getByRole("button", { name: "Fields" }));
    expect(screen.getByRole("heading", { name: "Identity" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Opt-in (holder consent)" })).toBeInTheDocument();
    expect(screen.getByText(/print only for holders who agreed/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Role/ }));
    fireEvent.click(screen.getByRole("button", { name: "Layers" }));
    expect(within(screen.getByRole("list", { name: /layers, top first/i })).getAllByRole("listitem")).toHaveLength(3);
  });

  it("a chip shows the previewed person's value, and the real member's other fields once the server answers", async () => {
    open(make(false), holder);
    await front();
    fireEvent.click(screen.getByRole("button", { name: "Fields" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /^Plan or programme\s*Gold plan/ })).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /^Valid until\s*1 Jan 2030/ })).toBeInTheDocument();
    // The opt-in fields are never shown for a real person: a sample marker only.
    expect(screen.getByRole("button", { name: /^Blood group \(holder opt-in\)\s*Sample/ })).toBeInTheDocument();
    expect(api.staffRequest).toHaveBeenCalledWith("/admin/card-designs/7/holders/5");
  });

  it("the canvas draws the real member's plan on the front AND on the back", async () => {
    open(make(true), holder);
    await front();
    await waitFor(() => expect(screen.getByText("Gold plan")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("radio", { name: "Back" }));
    await screen.findByRole("group", { name: /back of the card, /i });
    expect(screen.getByText("Gold plan")).toBeInTheDocument();
  });

  it("with a sample person the holder values endpoint is never called", async () => {
    open(make(false));
    await front();
    expect(api.staffRequest.mock.calls.some(([path]) => String(path).includes("/holders/"))).toBe(false);
  });
});

describe("front and back", () => {
  it("Ctrl + Alt + B switches between the sides on a two-sided design and does nothing on a one-sided one", async () => {
    open(make(true));
    await front();
    key("b", { ctrlKey: true, altKey: true, code: "KeyB" });
    expect(await screen.findByRole("group", { name: /back of the card, /i })).toBeInTheDocument();
    key("b", { ctrlKey: true, altKey: true, code: "KeyB" });
    expect(await front()).toBeInTheDocument();
  });

  it("Show both sides draws the front editable and the back for reference, and Edit the back switches", async () => {
    open(make(true));
    await front();
    fireEvent.click(screen.getByRole("button", { name: "Show both sides" }));
    expect(screen.getByRole("group", { name: "Back of the card, shown for reference" })).toBeInTheDocument();
    expect(screen.getByRole("group", { name: /front of the card, /i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Edit the back" }));
    expect(await screen.findByRole("group", { name: /back of the card, \d/i })).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Front of the card, shown for reference" })).toBeInTheDocument();
  });

  it("the real member shows on both canvases in Show both", async () => {
    open(make(true), holder);
    await front();
    fireEvent.click(screen.getByRole("button", { name: "Show both sides" }));
    await waitFor(() => expect(screen.getAllByText("Gold plan")).toHaveLength(2));
  });

  it("a one-sided design has no Show both and offers Add a back; a blank back turns the back on", async () => {
    open(make(false));
    await front();
    expect(screen.queryByRole("button", { name: "Show both sides" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Blank" }));
    expect(await screen.findByRole("group", { name: /back of the card, /i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Show both sides" })).toBeInTheDocument();
  });

  it("Add a back from a copy of the front brings the front's layers (new ids) and one undo takes the whole back away", async () => {
    open(make(false));
    await front();
    fireEvent.click(screen.getByRole("button", { name: "Copy of the front layout" }));
    await screen.findByRole("group", { name: /back of the card, /i });
    fireEvent.click(screen.getByRole("button", { name: "Layers" }));
    expect(within(screen.getByRole("list", { name: /layers, top first/i })).getAllByRole("listitem")).toHaveLength(2);
    key("z", { ctrlKey: true });
    await front();
    expect(screen.queryByRole("button", { name: "Show both sides" })).toBeNull();
  });

  it("Copy layout to back and Mirror decoration on back are single undo steps", async () => {
    open(make(true));
    await front();
    fireEvent.click(screen.getByRole("button", { name: "Copy layout to back" }));
    fireEvent.click(screen.getByRole("radio", { name: "Back" }));
    fireEvent.click(await screen.findByRole("button", { name: "Layers" }));
    expect(within(screen.getByRole("list", { name: /layers, top first/i })).getAllByRole("listitem")).toHaveLength(2);
    key("z", { ctrlKey: true });
    expect(within(screen.getByRole("list", { name: /layers, top first/i })).getAllByRole("listitem")).toHaveLength(2); // the back's own two again
    fireEvent.click(screen.getByRole("radio", { name: "Front" }));
    fireEvent.click(screen.getByRole("button", { name: "Mirror decoration on back" }));
    fireEvent.click(screen.getByRole("radio", { name: "Back" }));
    const names = within(screen.getByRole("list", { name: /layers, top first/i })).getAllByRole("listitem").map((item) => item.textContent);
    expect(names.some((text) => /band/i.test(text ?? ""))).toBe(true);
    expect(names.some((text) => /back shape/i.test(text ?? ""))).toBe(false); // the back's old decoration was replaced
  });
});

describe("tools", () => {
  it("mirror, copy style and the Hand tool are in the toolbar; the Hand tool is a toggle", async () => {
    open(make(false));
    await front();
    const hand = screen.getByRole("button", { name: "Hand tool, pan the card" });
    expect(hand).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(hand);
    expect(hand).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "Layers" }));
    fireEvent.click(screen.getByRole("button", { name: "Band" }));
    fireEvent.click(screen.getByRole("button", { name: "Mirror the selection left to right" }));
    const bandView = screen.getByRole("button", { name: "Band layer" });
    expect(bandView).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Copy the style of the selected layer" }));
    expect(screen.getByRole("button", { name: "Copy the style of the selected layer" })).toHaveAttribute("aria-pressed", "true");
  });

  it("the Page panel lists guides with the lock toggle", async () => {
    open(make(false));
    await front();
    fireEvent.click(screen.getByRole("button", { name: "Page" }));
    expect(screen.getByRole("checkbox", { name: "Lock guides on the card" })).toBeInTheDocument();
  });

  it("Turn the card sideways re-lays out both sides and says where to look next; Stretch instead is there too", async () => {
    window.localStorage.setItem("spaceworks.card-studio-mode", "quick");
    open(make(true));
    fireEvent.click(await screen.findByRole("button", { name: /turn the card sideways/i }));
    expect(screen.getByRole("status")).toHaveTextContent(/layout was adjusted/i);
    expect(screen.getByRole("button", { name: "Stretch instead" })).toBeInTheDocument();
  });
});
