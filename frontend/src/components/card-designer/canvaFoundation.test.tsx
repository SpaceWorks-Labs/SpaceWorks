// CARD-STUDIO-CANVA lane L0: the studio registries render what the lanes contribute, in order; the mechanical file splits keep
// every exported name; newLayer is unchanged for every kind; the shared contracts (crop dialog, brand kit) typecheck.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { Star } from "lucide-react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// The four lane files are replaced by mutable objects so a test can contribute entries the way a lane would.
const lanes = vi.hoisted(() => ({ canvas: {} as Record<string, unknown>, elements: {} as Record<string, unknown>,
  text: {} as Record<string, unknown>, brand: {} as Record<string, unknown> }));
vi.mock("./studioRegistry/laneCanvas", () => ({ laneCanvas: lanes.canvas }));
vi.mock("./studioRegistry/laneElements", () => ({ laneElements: lanes.elements }));
vi.mock("./studioRegistry/laneText", () => ({ laneText: lanes.text }));
vi.mock("./studioRegistry/laneBrand", () => ({ laneBrand: lanes.brand }));

import { AddLayerMenu } from "./AddLayerMenu";
import type { BrandKit as KitFromQuery } from "./brandKit";
import type { BrandKit } from "./brandKitTypes";
import type { CardDocument, Layer, LayerKind } from "./cardTypes";
import * as certificateInspectors from "./CertificateInspectors";
import { CROP_ASPECTS, type ImageCropDialogProps } from "./cropTypes";
import { newLayer } from "./designDocument";
import { doc, layer, side } from "./designerFixtures.test";
import { designIssues } from "./designIssues";
import { DesignerSidePanel } from "./DesignerSidePanel";
import * as imageInspectors from "./ImageInspectors";
import * as layerImage from "./layerViewsImage";
import * as layerMedia from "./layerViewsMedia";
import * as layerShape from "./layerViewsShape";
import { LayerInspector } from "./LayerInspector";
import * as mediaInspectors from "./MediaInspectors";
import * as shapeInspector from "./ShapeInspector";
import { StudioRail } from "./StudioChrome";
import { addMenuGroups } from "./studioRegistry/addMenu";
import { inspectorSections, preflightChecks } from "./studioRegistry/inspector";
import { panels } from "./studioRegistry/panels";
import { toolbarGroups } from "./studioRegistry/toolbar";
import { byOrder, type InspectorSectionProps } from "./studioRegistry/types";
import type { DesignerEditing } from "./useDesignerEditing";

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
beforeEach(() => { for (const lane of Object.values(lanes)) for (const key of Object.keys(lane)) delete lane[key]; });

const Marker = ({ text }: { text: string }) => <p>{text}</p>;
const section = (id: string, order: number, applies: (layer: Layer) => boolean = () => true) =>
  ({ id, order, title: () => `Section ${id}`, applies, Component: (_props: InspectorSectionProps) => <Marker text={`body ${id}`} /> });

describe("the registries", () => {
  it("are empty until a lane contributes, and sorted by order then id", () => {
    expect(inspectorSections()).toEqual([]);
    expect(preflightChecks()).toEqual([]);
    expect(panels()).toEqual([]);
    expect(addMenuGroups()).toEqual([]);
    expect(toolbarGroups()).toEqual([]);
    expect(byOrder([{ id: "b", order: 2 }, { id: "z", order: 1 }, { id: "a", order: 2 }]).map((item) => item.id)).toEqual(["z", "a", "b"]);
  });

  it("collect every lane's entries", () => {
    lanes.canvas.toolbarGroups = [{ id: "c", order: 20, Component: () => null }];
    lanes.brand.toolbarGroups = [{ id: "b", order: 10, Component: () => null }];
    expect(toolbarGroups().map((item) => item.id)).toEqual(["b", "c"]);
  });
});

describe("LayerInspector", () => {
  const props = { side: side([layer({ id: "l1", kind: "text", text: "Hi" })]), designId: 1, stock: "cr80-landscape", assetColours: {},
    onChange: () => undefined, readOnly: false };
  const text = layer({ id: "l1", kind: "text", text: "Hi" });
  // Other lanes may add inspector content of their own, so the built-in anchors are checked as an ordered subsequence.
  const inOrder = (all: (string | undefined)[], wanted: string[]) =>
    wanted.every((item, index) => all.indexOf(item) >= 0 && (index === 0 || all.indexOf(item) > all.indexOf(wanted[index - 1])));
  const titles = () => Array.from(document.querySelectorAll("summary")).map((node) => node.textContent?.replace("›", "").trim());

  it("keeps its built-in sections when no lane contributes", () => {
    render(<LayerInspector {...props} layer={text} />);
    expect(inOrder(titles(), ["Position and size", "Text", "Arrange"])).toBe(true);
  });

  it("renders the lanes' sections around the built-in ones by order and only where they apply", () => {
    lanes.canvas.inspectorSections = [section("late", 950), section("before", 50), section("hidden", 60, () => false)];
    lanes.text.inspectorSections = [section("after-kind", 210), section("after-position", 150)];
    render(<LayerInspector {...props} layer={text} />);
    expect(inOrder(titles(), ["Section before", "Position and size", "Section after-position", "Text", "Section after-kind", "Arrange",
      "Section late"])).toBe(true);
    expect(screen.getByText("body after-kind")).toBeTruthy();
    expect(screen.queryByText("body hidden")).toBeNull();
  });

  it("only renders a section whose applies() accepts the selected layer", () => {
    lanes.elements.inspectorSections = [section("imagesOnly", 150, (item) => item.kind === "image")];
    render(<LayerInspector {...props} layer={text} />);
    expect(screen.queryByText("Section imagesOnly")).toBeNull();
  });
});

describe("the rail and the side panel", () => {
  const editing = { canEdit: true, add: vi.fn() } as unknown as DesignerEditing;
  const subject = { id: 1, answer_fields: [], domain: "member_cards" as const };
  const document = doc([layer({ id: "l1" })]);

  it("shows a registered panel among the built-in ones, in order", () => {
    lanes.elements.panels = [{ id: "colours", order: 250, label: () => "Colours", icon: Star, Component: () => null }];
    render(<StudioRail panel="add" onPanel={() => undefined} onTemplates={() => undefined} flagged={0} />);
    const labels = screen.getAllByRole("button").map((button) => button.getAttribute("title"));
    expect(labels.indexOf("Colours")).toBe(labels.indexOf("Layers") + 1);
    expect(labels.indexOf("Colours")).toBeLessThan(labels.indexOf("Background"));
  });

  it("hides a registered panel on a certificate draft when it asks to", () => {
    lanes.brand.panels = [{ id: "brand", order: 250, label: () => "Brand", icon: Star, Component: () => null, visible: ({ noHistory }: { noHistory: boolean }) => !noHistory }];
    render(<StudioRail panel="add" onPanel={() => undefined} onTemplates={() => undefined} flagged={0} noHistory />);
    expect(screen.queryByTitle("Brand")).toBeNull();
  });

  it("renders the active registered panel with its title and props", () => {
    const Probe = ({ sideName, readOnly }: { sideName: string; readOnly: boolean }) => <p>{`probe ${sideName} ${readOnly}`}</p>;
    lanes.brand.panels = [{ id: "brand", order: 250, label: () => "Brand kit", icon: Star, Component: Probe }];
    render(<DesignerSidePanel panel="brand" design={subject} document={document} sideName="front" selection={[]} editing={editing}
      onPick={() => undefined} onAssetColour={() => undefined} update={() => undefined} issues={[]} onIssue={() => undefined} values={{}} />);
    expect(screen.getByRole("heading", { name: "Brand kit" })).toBeTruthy();
    expect(screen.getByText("probe front false")).toBeTruthy();
  });

  it("adds the lanes' preflight checks to the Checks panel", () => {
    lanes.brand.preflightChecks = [(_document: CardDocument, context: { assetColours: Record<string, string> }) =>
      [{ id: "alt:front:l1", severity: "warn", side: "front", layerId: "l1", message: `No alt text (${Object.keys(context.assetColours).length})` }]];
    render(<DesignerSidePanel panel="checks" design={subject} document={document} sideName="front" selection={[]} editing={editing}
      onPick={() => undefined} onAssetColour={() => undefined} update={() => undefined} issues={designIssues(document, "member_cards", { a: "#000000" })} onIssue={() => undefined} values={{}} />);
    expect(screen.getByText("No alt text (1)")).toBeTruthy();
  });

  it("appends the lanes' add-menu groups below the built-in tiles", () => {
    lanes.elements.addMenuGroups = [{ id: "frames", order: 10, title: () => "Frames", Component: ({ full }: { full: boolean }) => <p>{`frames full=${full}`}</p> }];
    wrap(<AddLayerMenu side={side([])} stock="cr80-landscape" domain="member_cards" designId={1} readOnly={false}
      onAdd={() => undefined} onAssetColour={() => undefined} />);
    expect(screen.getByRole("heading", { name: "Frames" })).toBeTruthy();
    expect(screen.getByText("frames full=false")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Text" })).toBeTruthy();
  });
});

describe("the mechanical splits", () => {
  it("keep every exported name, and the barrels re-export the same functions", () => {
    expect(Object.keys(layerImage)).toEqual(expect.arrayContaining(["ImageLayerView", "PhotoLayerView", "SampleCutout"]));
    expect(Object.keys(layerShape)).toEqual(expect.arrayContaining(["ShapeSvg", "usesSvgShape"]));
    expect(Object.keys(layerMedia)).toEqual(expect.arrayContaining(["ImageLayerView", "PhotoLayerView", "SampleCutout", "ShapeSvg", "usesSvgShape"]));
    for (const name of ["ImageLayerView", "PhotoLayerView", "SampleCutout"] as const) expect(layerMedia[name]).toBe(layerImage[name]);
    for (const name of ["ShapeSvg", "usesSvgShape"] as const) expect(layerMedia[name]).toBe(layerShape[name]);
    expect(Object.keys(mediaInspectors)).toEqual(expect.arrayContaining(["CertificatePieceInspector", "ImageInspector", "PhotoInspector", "ShapeInspector"]));
    expect(Object.keys(imageInspectors)).toEqual(expect.arrayContaining(["ImageInspector", "PhotoInspector"]));
    expect(Object.keys(shapeInspector)).toContain("ShapeInspector");
    expect(Object.keys(certificateInspectors)).toEqual(["CertificatePieceInspector"]);
    expect(mediaInspectors.ImageInspector).toBe(imageInspectors.ImageInspector);
    expect(mediaInspectors.PhotoInspector).toBe(imageInspectors.PhotoInspector);
    expect(mediaInspectors.ShapeInspector).toBe(shapeInspector.ShapeInspector);
    expect(mediaInspectors.CertificatePieceInspector).toBe(certificateInspectors.CertificatePieceInspector);
  });
});

describe("newLayer", () => {
  const kinds: LayerKind[] = ["text", "data_field", "image", "logo", "photo", "desk_qr", "verify_qr", "barcode", "shape", "band",
    "perforation", "icon", "signature", "signature_row", "seal", "certificate_id"];
  const target = side([], 85.6, 53.98);
  const NEW_KEYS = ["text_case", "curve_deg", "hollow", "adjust", "alt", "arrow", "dash", "pattern"];

  it("carries none of the Canva keys for any kind (a new layer normalises to today's look)", () => {
    for (const kind of kinds) {
      const row = newLayer(kind, target, "cr80-landscape");
      expect(Object.keys(row).filter((key) => NEW_KEYS.includes(key)), kind).toEqual([]);
    }
  });

  it("keeps exactly its pre-Canva keys per kind", () => {
    const shape = Object.fromEntries(kinds.map((kind) => [kind, Object.keys(newLayer(kind, target, "cr80-landscape")).sort().join(",")]));
    expect(shape).toMatchInlineSnapshot(`
      {
        "band": "fill,h_mm,hidden,id,kind,locked,name,opacity,radius_mm,rotation,w_mm,x_mm,y_mm",
        "barcode": "h_mm,hidden,id,kind,locked,name,opacity,rotation,show_text,source,w_mm,x_mm,y_mm",
        "certificate_id": "align,colour,font_family,font_size_pt,font_weight,format,h_mm,hidden,id,kind,line_height,locked,name,opacity,rotation,shrink_to_fit,tracking_pt,uppercase,valign,w_mm,x_mm,y_mm",
        "data_field": "align,colour,field,font_family,font_size_pt,font_weight,h_mm,hidden,id,kind,line_height,locked,name,opacity,rotation,shrink_to_fit,text,tracking_pt,uppercase,valign,w_mm,x_mm,y_mm",
        "desk_qr": "h_mm,hidden,id,kind,locked,name,opacity,rotation,w_mm,x_mm,y_mm",
        "icon": "colour,h_mm,hidden,icon,id,kind,locked,name,opacity,rotation,w_mm,x_mm,y_mm",
        "image": "fit,h_mm,hidden,id,kind,locked,name,opacity,rotation,w_mm,x_mm,y_mm",
        "logo": "h_mm,hidden,id,kind,locked,name,opacity,rotation,source,tile,w_mm,x_mm,y_mm",
        "perforation": "colour,h_mm,hidden,id,kind,locked,name,opacity,orientation,rotation,w_mm,x_mm,y_mm",
        "photo": "duotone_dark,duotone_light,filter,h_mm,hidden,id,kind,locked,name,opacity,rotation,shape,w_mm,x_mm,y_mm",
        "seal": "align,colour,fill,font_family,font_size_pt,font_weight,h_mm,hidden,id,kind,label,line_height,locked,name,opacity,ring_text,ring_text_colour,rotation,shrink_to_fit,stroke,stroke_mm,style,tracking_pt,uppercase,valign,w_mm,x_mm,y_mm",
        "shape": "fill,h_mm,hidden,id,kind,locked,name,opacity,radius_mm,rotation,shape,stroke,stroke_mm,w_mm,x_mm,y_mm",
        "signature": "align,colour,font_family,font_size_pt,font_weight,h_mm,hidden,id,kind,line_height,locked,name,opacity,rotation,rule,show_image,show_name,show_title,shrink_to_fit,signatory_slot,tracking_pt,uppercase,valign,w_mm,x_mm,y_mm",
        "signature_row": "align,colour,font_family,font_size_pt,font_weight,gap_mm,h_mm,hidden,id,kind,line_height,locked,name,opacity,rotation,rule,show_image,show_name,show_title,shrink_to_fit,slots,tracking_pt,uppercase,valign,w_mm,x_mm,y_mm",
        "text": "align,colour,font_family,font_size_pt,font_weight,h_mm,hidden,id,kind,line_height,locked,name,opacity,rotation,shrink_to_fit,text,tracking_pt,uppercase,valign,w_mm,x_mm,y_mm",
        "verify_qr": "h_mm,hidden,id,kind,locked,name,opacity,rotation,w_mm,x_mm,y_mm",
      }
    `);
  });
});

describe("the shared contracts", () => {
  it("define the crop dialog props and the brand kit the other lanes build against", () => {
    const props: ImageCropDialogProps = { source: "https://example.test/a.png", mode: "zoomFocal", aspect: CROP_ASPECTS[0].aspect, shape: "rect",
      onApply: (result) => void result, onCancel: () => undefined };
    expect(props.mode).toBe("zoomFocal");
    expect(CROP_ASPECTS.map((item) => item.label)).toEqual(["1:1", "4:5", "3:4", "Free"]);
    // The query's own BrandKit type is a subset of the extended one: an older server response still fits.
    const old: KitFromQuery = { colours: [], logos: [], fonts: [] };
    const kit: BrandKit = { ...old, heading_font: "Outfit", saved_colours: ["#006E63"] };
    expect(kit.saved_colours).toHaveLength(1);
  });

  it("export the colour-path registry the colour tools are tested against", () => {
    const file = resolve(__dirname, "../../../../backend/apps/card_designs/fixtures/colour_paths.json");
    const data = JSON.parse(readFileSync(file, "utf-8")) as { paths: string[]; layer_kinds: Record<string, string[]> };
    expect(data.paths).toContain("watermark.colour");
    expect(data.paths).toContain("front.layers[].pattern.colour");
    expect(data.paths.filter((path) => path.startsWith("front.")).length).toBe(data.paths.filter((path) => path.startsWith("back.")).length);
    expect(data.layer_kinds["front.layers[].fill"]).toContain("band");
  });
});
