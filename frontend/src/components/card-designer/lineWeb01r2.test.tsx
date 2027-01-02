// line-web-01-r2 F1-F3: the asset library, "Preview as" and the space templates read the standard page and load the
// next one on request; "Preview as" searches on the server (debounced); the CardDocument type matches what the server
// stores (every required key of the TS type is present, with its type, in each server-normalised fixture document).
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import type { CardTemplate as WireCardTemplate } from "../../generated/api";
import { staffRequest } from "../../lib/api";
import { AssetLibrary } from "./AssetLibrary";
import type { CardDesign, CardDocument, CardTemplate, Layer, Side } from "./cardTypes";
import { doc } from "./designerFixtures.test";
import { PreviewAsControl } from "./PreviewAsControl";
import { StudioTemplates } from "./StudioTemplates";

vi.mock("./CardLayerView", async (original) => ({ ...await original<object>(), useAssetUrl: () => null }));
vi.mock("../../lib/api", async (original) => ({ ...await original<object>(), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset(); });

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}
const page = <T,>(results: T[], count: number, next: string | null, extra: object = {}) =>
  ({ count, next, previous: null, results, ...extra });
const answer = (routes: Record<string, unknown>) => request.mockImplementation(async (path: string) => {
  if (path in routes) return routes[path];
  throw new Error(`unexpected ${path}`);
});
const design = { id: 1, domain: "member_cards", name: "Member ID", revision: 5, status: "draft", document: doc([]) } as CardDesign;

it("loads the library's second page when Show more is pressed", async () => {
  const asset = (index: number) => ({ asset_id: `a${index}`, kind: "image", width_px: 100 + index, height_px: 60, size_bytes: 1,
    mean_colour: "#FFFFFF", created_at: "2026-12-01T00:00:00Z" });
  const all = Array.from({ length: 30 }, (_, index) => asset(index));
  answer({ "/admin/card-designs/1/asset-library?page=1": page(all.slice(0, 24), 30, "next"),
    "/admin/card-designs/1/asset-library?page=2": page(all.slice(24), 30, null) });
  mount(<AssetLibrary designId={1} side={doc([]).front} stock="cr80-landscape" readOnly={false}
    onBackground={vi.fn()} onAdd={vi.fn()} onAssetColour={vi.fn()} />);
  fireEvent.click(await screen.findByRole("button", { name: "Show more" }));
  await waitFor(() => expect(screen.getAllByRole("button", { name: /^Delete… Picture/ })).toHaveLength(30));
  expect(screen.getByRole("button", { name: /^Delete… Picture 30, 129 × 60 px/ })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Show more" })).not.toBeInTheDocument();
});

const holder = (id: number, name: string) => ({ id, kind: "member_card", name, number: `TNK-${id}`, label: "" });

it("searches holders on the server once typing settles and pages through every holder", async () => {
  const newest = Array.from({ length: 24 }, (_, index) => holder(100 - index, `Member ${index + 1}`));
  answer({ "/admin/card-designs/1/holders?page=1": page(newest, 25, "next", { truncated: false }),
    "/admin/card-designs/1/holders?page=2": page([holder(76, "Member 25")], 25, null, { truncated: false }),
    "/admin/card-designs/1/holders?q=Old%20Timer&page=1": page([holder(1, "Old Timer")], 1, null, { truncated: false }) });
  mount(<PreviewAsControl design={design} document={design.document} person={{ kind: "short" }} onPerson={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: /^Preview as: / }));
  expect(await screen.findByRole("button", { name: /Member 24/ })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Show more people" }));
  expect(await screen.findByRole("button", { name: /Member 25/ })).toBeVisible();
  const search = screen.getByRole("searchbox", { name: "Search by name or number" });
  fireEvent.change(search, { target: { value: "Old" } });
  fireEvent.change(search, { target: { value: "Old Timer" } });
  expect(await screen.findByRole("button", { name: /Old Timer/ })).toBeVisible();
  await waitFor(() => expect(screen.queryByRole("button", { name: /Member 1\b/ })).not.toBeInTheDocument());
  // Debounced: the half-typed "Old" never reached the server.
  expect(request.mock.calls.map(([path]) => path).filter((path) => String(path).includes("q="))).toEqual(
    ["/admin/card-designs/1/holders?q=Old%20Timer&page=1"]);
});

it("asks for a narrower search when more member cards match than the picker walks", async () => {
  answer({ "/admin/card-designs/1/holders?page=1": page([holder(5, "Asha")], 240, null, { truncated: true }) });
  mount(<PreviewAsControl design={design} document={design.document} person={{ kind: "short" }} onPerson={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: /^Preview as: / }));
  expect(await screen.findByText("Showing the newest people. Search by name or number to find someone else.")).toBeVisible();
});

it("pages the space's templates from the server", async () => {
  const rows = Array.from({ length: 30 }, (_, index) => ({ source: "space", id: index + 10, kind: "card", key: null,
    name: `Template ${index + 1}` }));
  answer({ "/admin/card-designs/1/templates": [],
    "/admin/makerspaces/1/card-templates?kind=card&source=space&page=1": page(rows.slice(0, 24), 30, "next"),
    "/admin/makerspaces/1/card-templates?kind=card&source=space&page=2": page(rows.slice(24), 30, null) });
  mount(<StudioTemplates design={design} makerspaceId={1} values={{ name: "Asha" }} open onAdopt={vi.fn()}
    flush={async () => {}} revision={() => 5} />);
  fireEvent.click(screen.getByRole("radio", { name: "This space" }));
  fireEvent.click(await screen.findByRole("button", { name: "Show more templates" }));
  await waitFor(() => expect(screen.getAllByRole("button", { name: /^Use Template / })).toHaveLength(30));
  expect(screen.queryByRole("button", { name: "Show more templates" })).not.toBeInTheDocument();
});

// The required keys of the TS types, checked against the types themselves: adding a required key to CardDocument, Side
// or Layer without listing it here fails the type check, so the runtime check below can never fall behind.
type RequiredKeys<T> = { [K in keyof T]-?: Record<never, never> extends Pick<T, K> ? never : K }[keyof T];
type Covers<T, L extends readonly unknown[]> = [Exclude<RequiredKeys<T>, L[number]>] extends [never] ? true : false;
const DOCUMENT_KEYS = ["version", "stock", "back_enabled", "mono", "watermark", "front", "back"] as const satisfies readonly RequiredKeys<CardDocument>[];
const SIDE_KEYS = ["page_width_mm", "page_height_mm", "background", "layers"] as const satisfies readonly RequiredKeys<Side>[];
const LAYER_KEYS = ["id", "kind", "name", "x_mm", "y_mm", "w_mm", "h_mm", "rotation", "opacity", "locked", "hidden"] as const satisfies readonly RequiredKeys<Layer>[];
const covered: [Covers<CardDocument, typeof DOCUMENT_KEYS>, Covers<Side, typeof SIDE_KEYS>, Covers<Layer, typeof LAYER_KEYS>] = [true, true, true];

const NUMBER = new Set(["page_width_mm", "page_height_mm", "x_mm", "y_mm", "w_mm", "h_mm", "rotation", "opacity"]);
const BOOLEAN = new Set(["back_enabled", "mono", "locked", "hidden"]);
function problems(document: Record<string, unknown>) {
  const found: string[] = [];
  const check = (where: string, value: Record<string, unknown>, keys: readonly string[]) => keys.forEach((key) => {
    const wanted = NUMBER.has(key) ? "number" : BOOLEAN.has(key) ? "boolean" : key === "layers" ? "array" : null;
    const actual = Array.isArray(value[key]) ? "array" : typeof value[key];
    if (!(key in value) || (wanted && actual !== wanted)) found.push(`${where}.${key}`);
  });
  check("document", document, DOCUMENT_KEYS);
  if (![2, 3].includes(document.version as number)) found.push("document.version");
  for (const name of ["front", "back"] as const) {
    const side = document[name] as Record<string, unknown>;
    check(name, side, SIDE_KEYS);
    ((side.layers as Record<string, unknown>[] | undefined) ?? []).forEach((layer, index) => check(`${name}.layers[${index}]`, layer, LAYER_KEYS));
  }
  return found;
}

it("matches CardDocument to the documents the server normalises and to the generated template type", () => {
  expect(covered).toEqual([true, true, true]);
  const fixture = {
    version: 3, stock: "cr80-landscape", back_enabled: false, mono: false,
    watermark: { kind: "none", text: "", asset_id: null, opacity_pct: 10, angle_deg: -30, colour: "#006E63" },
    front: { page_width_mm: 85.6, page_height_mm: 54, background: { kind: "colour", colour: "#FFFFFF" }, layers: [] },
    back: { page_width_mm: 85.6, page_height_mm: 54, background: { kind: "colour", colour: "#FFFFFF" }, layers: [] },
  } satisfies CardDocument;
  const template = { key: "studio_lanyard", label: "Lanyard", theme: "light", document: fixture } satisfies CardTemplate;
  const wire: WireCardTemplate = template;  // the studio's template is still the generated wire shape
  expect(problems(wire.document as Record<string, unknown>)).toEqual([]);
  const fixtures = resolve(__dirname, "../../../../backend/apps/card_designs/fixtures");
  const served = ["studio_compat_cases.json", "canva_legacy_docs.json"].flatMap((name) =>
    (JSON.parse(readFileSync(resolve(fixtures, name), "utf8")) as { cases: { id: string; expected: Record<string, unknown> }[] }).cases);
  expect(served.length).toBeGreaterThan(40);
  for (const { id, expected } of served) expect([id, problems(expected)]).toEqual([id, []]);
});
