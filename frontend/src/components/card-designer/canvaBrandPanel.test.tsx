// Card Studio lane L4: the Brand panel (logo colours with AA hints, saved colours, brand fonts with optimistic concurrency) and
// "Apply brand to both sides". The swatch rows under every colour field also include the saved and logo colours.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ staffRequest: vi.fn(), staffRequestBlob: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<typeof import("../../lib/api")>()), ...api }));
vi.mock("../../features/staff/ImageUploader", () => ({ uploadPublicImage: vi.fn() }));

import { applyBrandFonts } from "./applyBrand";
import type { SpaceBrandKit } from "./brandApi";
import { kitSwatches } from "./brandKit";
import { BrandPanel } from "./BrandPanel";
import type { CardDocument } from "./cardTypes";
import { doc, layer } from "./designerFixtures.test";
import { laneBrand } from "./studioRegistry/laneBrand";
import type { PanelProps } from "./studioRegistry/types";

const kit = (extra: Partial<SpaceBrandKit> = {}): SpaceBrandKit => ({ makerspace_id: 7, makerspace_name: "Maker Hub", logo_url: null, revision: 3,
  colours: [{ label: "Space colour", hex: "#006E63" }], logos: [], fonts: ["Outfit"], saved_colours: ["#112233"], heading_font: "", body_font: "",
  logo_colours: [{ hex: "#0B1F66", ratio_on_white: 15.2, ratio_on_dark: 1.2, aa_text_on_white: true, aa_text_on_dark: false },
    { hex: "#FFE600", ratio_on_white: 1.3, ratio_on_dark: 12, aa_text_on_white: false, aa_text_on_dark: true }], ...extra });

function mount(data: SpaceBrandKit, document: CardDocument = doc([])) {
  api.staffRequest.mockImplementation(async (_path: string, init?: { method?: string }) => {
    if (init?.method === "PUT") return { ...data, revision: data.revision + 1 };
    return data;
  });
  const update = vi.fn();
  const props = { design: { id: 5, answer_fields: [], domain: "member_cards" }, document, sideName: "front", selection: [], update, values: {},
    readOnly: false, editing: {}, onAssetColour: vi.fn() } as unknown as PanelProps;
  const node: ReactNode = <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><BrandPanel {...props} /></QueryClientProvider>;
  return { ...render(node), update };
}
const puts = () => api.staffRequest.mock.calls.filter(([, init]) => init?.method === "PUT");

beforeEach(() => { api.staffRequest.mockReset(); });

describe("the Brand panel", () => {
  it("shows the logo colours with AA hints on white and on dark", async () => {
    mount(kit());
    expect(await screen.findByText("#0B1F66")).toBeTruthy();
    expect(screen.getByText("AA text on white")).toBeTruthy();
    expect(screen.getByText("Low contrast on dark")).toBeTruthy();
    expect(screen.getByText("Low contrast on white")).toBeTruthy();
    expect(screen.getByText("AA text on dark")).toBeTruthy();
  });

  it("explains an empty palette: no logo yet, or none readable", async () => {
    const view = mount(kit({ logo_colours: [] }));
    expect(await screen.findByText("Add a logo to see its colours here.")).toBeTruthy();
    view.unmount();
    mount(kit({ logo_colours: [], logo_url: "https://cdn.test/logo.png" }));
    expect(await screen.findByText("No colours could be read from the logo.")).toBeTruthy();
  });

  it("saves a logo colour with the revision it read, appended to the saved colours", async () => {
    mount(kit());
    fireEvent.click(await screen.findByRole("button", { name: "Save #0B1F66 to the brand colours" }));
    await waitFor(() => expect(puts()).toHaveLength(1));
    expect(puts()[0][0]).toBe("/admin/makerspaces/7/card-brand-kit");
    expect(JSON.parse(puts()[0][1].body)).toEqual({ expected_revision: 3, saved_colours: ["#112233", "#0B1F66"] });
  });

  it("removes a saved colour", async () => {
    mount(kit());
    fireEvent.click(await screen.findByRole("button", { name: "Remove #112233" }));
    await waitFor(() => expect(puts()).toHaveLength(1));
    expect(JSON.parse(puts()[0][1].body)).toEqual({ expected_revision: 3, saved_colours: [] });
  });

  it("stops at twelve saved colours", async () => {
    const twelve = Array.from({ length: 12 }, (_value, index) => `#00000${index.toString(16).toUpperCase()}`);
    mount(kit({ saved_colours: twelve }));
    expect(((await screen.findByRole("button", { name: /Colour limit reached/ })) as HTMLButtonElement).disabled).toBe(true);
  });

  it("saves the heading and body fonts from the allow-list", async () => {
    mount(kit());
    fireEvent.change(await screen.findByLabelText("Heading font"), { target: { value: "Bebas Neue" } });
    await waitFor(() => expect(puts()).toHaveLength(1));
    expect(JSON.parse(puts()[0][1].body)).toEqual({ expected_revision: 3, heading_font: "Bebas Neue" });
  });

  it("says so when someone else changed the kit (409) and reloads it", async () => {
    mount(kit());
    api.staffRequest.mockImplementation(async (_path: string, init?: { method?: string }) => {
      if (init?.method === "PUT") throw new Error("Someone else changed the brand kit. Reload to see their changes.");
      return kit();
    });
    fireEvent.change(await screen.findByLabelText("Body font"), { target: { value: "Outfit" } });
    expect(await screen.findByText(/Someone else changed the brand kit/)).toBeTruthy();
    await waitFor(() => expect(api.staffRequest.mock.calls.filter(([, init]) => !init?.method).length).toBeGreaterThan(1));
  });

  it("applies the brand fonts to both sides as one document change", async () => {
    const document = doc([layer({ kind: "text", text: "Ada", font_size_pt: 18 }), layer({ kind: "text", text: "Member", font_size_pt: 8 })],
      [layer({ kind: "text", text: "Back head", font_size_pt: 16 })]);
    const { update } = mount(kit({ heading_font: "Bebas Neue", body_font: "Outfit" }), document);
    fireEvent.click(await screen.findByRole("button", { name: "Apply brand to both sides" }));
    expect(update).toHaveBeenCalledTimes(1);
    const next = update.mock.calls[0][0](document) as CardDocument;
    expect(next.front.layers.map((item) => item.font_family)).toEqual(["Bebas Neue", "Outfit"]);
    expect(next.back.layers.map((item) => item.font_family)).toEqual(["Bebas Neue"]);
    expect(screen.getByRole("status").textContent).toContain("3 text layers");
  });

  it("keeps Apply disabled until the space has chosen a brand font", async () => {
    mount(kit());
    expect(((await screen.findByRole("button", { name: "Apply brand to both sides" })) as HTMLButtonElement).disabled).toBe(true);
  });

  it("is a Brand rail panel, hidden on a certificate draft", () => {
    const [panel] = laneBrand.panels ?? [];
    expect(panel.id).toBe("brand");
    expect(panel.visible?.({ noHistory: true })).toBe(false);
    expect(panel.visible?.({ noHistory: false })).toBe(true);
  });
});

describe("applyBrandFonts", () => {
  it("scales the heading threshold with the card height and leaves other layers and spans alone", () => {
    const tall = doc([layer({ kind: "text", font_size_pt: 20 }), layer({ kind: "shape" }), layer({ kind: "text", font_size_pt: 16, spans: [{ text: "x", font_family: "Pacifico" }] })]);
    tall.front = { ...tall.front, page_height_mm: 107.96 };  // twice a standard card: headings start at 28 pt
    const { document, changed } = applyBrandFonts(tall, { heading: "Bebas Neue", body: "Outfit" });
    expect(changed).toBe(2);
    expect(document.front.layers.map((item) => item.font_family)).toEqual(["Outfit", undefined, "Outfit"]);
    expect(document.front.layers[2].spans?.[0].font_family).toBe("Pacifico");
  });
  it("changes nothing, and returns the same document, when the fonts already match or are unset", () => {
    const same = doc([layer({ kind: "text", font_size_pt: 18, font_family: "Bebas Neue" })]);
    expect(applyBrandFonts(same, { heading: "Bebas Neue" }).document).toBe(same);
    expect(applyBrandFonts(same, {}).changed).toBe(0);
  });
  it("snaps the weight to one the family ships", () => {
    const { document } = applyBrandFonts(doc([layer({ kind: "text", font_size_pt: 18, font_weight: 700 })]), { heading: "Bebas Neue" });
    expect(document.front.layers[0].font_weight).toBe(400);
  });
});

describe("the swatches under every colour field", () => {
  it("list space colours, saved colours and logo colours before the product palette, without duplicates", () => {
    const swatches = kitSwatches(kit({ saved_colours: ["#006E63", "#112233"] }));
    expect(swatches.slice(0, 4).map((swatch) => swatch.hex)).toEqual(["#006E63", "#112233", "#0B1F66", "#FFE600"]);
    expect(new Set(swatches.map((swatch) => swatch.hex)).size).toBe(swatches.length);
  });
  it("drops anything that is not #RRGGBB", () => {
    expect(kitSwatches(kit({ saved_colours: ["red", "#12345"], logo_colours: [] })).every((swatch) => /^#[0-9A-F]{6}$/.test(swatch.hex))).toBe(true);
  });
});

it("preserves a brand-kit refusal after retrying an outage", async () => {
  const { StructuredApiError } = await import("../../lib/api");
  api.staffRequest.mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "The brand kit is unavailable." }))
    .mockRejectedValueOnce(new StructuredApiError(403, { code: "permission_denied", detail: "You cannot see this brand kit." }));
  mount(kit());
  expect(await screen.findByText("The brand kit is unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("You cannot see this brand kit.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});
