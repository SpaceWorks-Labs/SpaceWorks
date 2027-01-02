// EVENT-DESIGNS (decision 999): a badge can start in the card studio (every studio tool, front and back), and a two-sided
// studio badge prints its back after its front at the desk and in bulk.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()),
  staffRequest: request, staffRequestBlob: vi.fn(async () => new Blob()) }));
vi.mock("zxing-wasm/writer", () => ({ setZXingModuleOverrides: vi.fn(), writeBarcode: vi.fn(async () => ({ image: null })) }));
vi.mock("../../../components/card-designer/CardDesigner", () => ({ CardDesigner: () => <p>Free canvas designer</p> }));
vi.mock("./DeskBadgeFace", () => ({ deskSize: () => ({ widthMm: 100, heightMm: 150 }),
  DeskBadgeFace: ({ face = "front" }: { face?: string }) => <div data-testid={`face-${face}`} /> }));

import type { DeskBadge, DeskDesign } from "./deskBadgeApi";
import { DeskBadgeFaces, hasBackFace } from "./DeskBadgeFaces";
import { RoleBadgeTabs } from "./RoleBadgeTabs";

const info = { event_id: 7, event_title: "Build Night", organisation_name: "Tinkerspace", role_badges: true,
  roles: [{ role: "attendee", design_id: null, format: "none", published: false }, { role: "crew", design_id: null, format: "none", published: false }],
  fields: [], max_print_fields: 8, sponsor_limit_max: 6, presets: [], templates: ["classic"],
  branding: { has_organisation_logo: false, has_event_logo: false, sponsor_count: 0 } };

function mount() {
  request.mockImplementation(async (path: string) => {
    if (path === "/admin/events/7/badge-designs") return info;
    if (path.startsWith("/admin/events/7/badge-designs/")) return { design: { id: 50, can_edit: true }, created: true };
    throw new Error(`Unexpected path ${path}`);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><RoleBadgeTabs eventId={7} /></QueryClientProvider>);
}
beforeEach(() => { request.mockReset(); });

describe("starting a badge", () => {
  it("offers the card studio first, and starts the attendee badge there", async () => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Start in the card studio (front and back)" }));
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/events/7/badge-designs/attendee",
      expect.objectContaining({ method: "POST", body: JSON.stringify({ restart: false, engine: "studio" }) })));
  });

  it("still offers the structured badge designer, which sends no engine (the server default)", async () => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Start the badge design" }));
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/events/7/badge-designs/attendee",
      expect.objectContaining({ body: JSON.stringify({ restart: false }) })));
  });

  it("a role can start its own studio badge", async () => {
    mount();
    fireEvent.click(await screen.findByRole("radio", { name: "Crew" }));
    fireEvent.click(screen.getByRole("button", { name: "Give Crew badges their own card-studio design" }));
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/events/7/badge-designs/crew",
      expect.objectContaining({ body: JSON.stringify({ restart: false, engine: "studio" }) })));
  });
});

const side = { page_width_mm: 100, page_height_mm: 150, layers: [] };
const design = (extra: Partial<DeskDesign>, document: Partial<DeskDesign["document"]> = {}): DeskDesign =>
  ({ design_id: 1, revision: 1, stock: "4x6", settings: null, document: { front: side, ...document }, ...extra });
const badge = { registration_id: 7, name: "Priya Raman", role: "attendee", answers: {}, checkin_payload: null } as unknown as DeskBadge;

describe("printing a badge's faces", () => {
  it("a studio badge with its back switched on prints the front, then the back", () => {
    const two = design({}, { back_enabled: true, back: side });
    expect(hasBackFace(two)).toBe(true);
    render(<DeskBadgeFaces badge={badge} design={two} logos={{}} pxPerMm={1} />);
    expect(screen.getAllByTestId(/face-/).map((node) => node.dataset.testid)).toEqual(["face-front", "face-back"]);
  });

  it("a one-sided studio badge, a switched-off back and a structured badge print one face", () => {
    for (const one of [design({}), design({}, { back_enabled: false, back: side }), design({ settings: {} as never }, { back_enabled: true, back: side })]) {
      expect(hasBackFace(one)).toBe(false);
    }
    render(<DeskBadgeFaces badge={badge} design={design({})} logos={{}} pxPerMm={1} />);
    expect(screen.getAllByTestId(/face-/)).toHaveLength(1);
  });
});
