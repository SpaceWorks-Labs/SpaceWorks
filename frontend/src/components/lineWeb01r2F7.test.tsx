// line-web-01-r2 F7: regression tests for round-1 fixes in shared components. Each `it` names the finding it guards
// and fails if that fix is reverted.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../lib/api", async (original) => ({ ...(await original<typeof import("../lib/api")>()), ...api }));
vi.mock("../features/staff/ImageUploader", () => ({ uploadPublicImage: vi.fn() }));

import { BrandPanel } from "./card-designer/BrandPanel";
import type { SpaceBrandKit } from "./card-designer/brandApi";
import type { CardDocument } from "./card-designer/cardTypes";
import { ColourPanel } from "./card-designer/ColourPanel";
import { doc, layer } from "./card-designer/designerFixtures.test";
import type { PanelProps } from "./card-designer/studioRegistry/types";
import { Companion } from "./delight/Companion";
import { DelightProvider } from "./delight/DelightProvider";
import { setDoorSounds } from "./delight/doorSounds";
import { MakerModeToggle } from "./delight/EasterEggs";
import { DoorSoundControl } from "./delight/SuccessCard";
import QrScanner from "./ui/QrScanner";

afterEach(() => { cleanup(); api.staffRequest.mockReset(); });

const props = (document: CardDocument, update: PanelProps["update"] = vi.fn()) => ({
  design: { id: 5, answer_fields: [], domain: "member_cards" }, document, sideName: "front", selection: [], update, values: {},
  readOnly: false, editing: {}, onAssetColour: vi.fn() }) as unknown as PanelProps;

it("P1-F4 renders the singular and plural brand-font and colour-side messages", async () => {
  const kit: SpaceBrandKit = { makerspace_id: 7, makerspace_name: "Maker Hub", logo_url: null, revision: 1, colours: [], logos: [],
    fonts: ["Outfit"], saved_colours: [], heading_font: "Bebas Neue", body_font: "Outfit", logo_colours: [] };
  api.staffRequest.mockResolvedValue(kit);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const one = render(<QueryClientProvider client={client}><BrandPanel {...props(doc([layer({ kind: "text", font_size_pt: 18 })]))} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Apply brand to both sides" }));
  expect(screen.getByText("Brand fonts applied to 1 text layer on the front and back.")).toBeInTheDocument();
  one.unmount();
  render(<QueryClientProvider client={client}><BrandPanel {...props(doc([layer({ kind: "text", font_size_pt: 18 }),
    layer({ kind: "text", font_size_pt: 8 })]))} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Apply brand to both sides" }));
  expect(screen.getByText("Brand fonts applied to 2 text layers on the front and back.")).toBeInTheDocument();
  cleanup();
  // The colour list: one use on one side, and a locale-formatted list of sides with the plural.
  const front = render(<ColourPanel {...props(doc([layer({ fill: "#AA0000" })]))} />);
  expect(screen.getByRole("button", { name: /#AA0000/ })).toHaveTextContent("1 use on front");
  front.unmount();
  render(<ColourPanel {...props(doc([layer({ fill: "#AA0000" })], [layer({ fill: "#AA0000" })]))} />);
  expect(screen.getByRole("button", { name: /#AA0000/ })).toHaveTextContent("2 uses on front and back");
});

function MakerMode() {
  const [active, setActive] = useState(false);
  return <MakerModeToggle mode={{ allowed: true, active, toggle: () => setActive(!active) } as Parameters<typeof MakerModeToggle>[0]["mode"]} />;
}

it("P4-F4 keeps each delight toggle's accessible name constant while aria-pressed carries the state", () => {
  setDoorSounds(false);
  render(<DelightProvider enabled><DoorSoundControl /><Companion /><MakerMode /></DelightProvider>);
  for (const name of ["Door sounds", "Workshop companion", "Maker mode"]) {
    expect(screen.getByRole("button", { name })).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(screen.getByRole("button", { name }));
    expect(screen.getByRole("button", { name })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name }));
    expect(screen.getByRole("button", { name })).toHaveAttribute("aria-pressed", "false");
  }
  setDoorSounds(false);
});

it("P6-F11 shows the translated camera refusal, never the browser's error.message", async () => {
  const previous = Object.getOwnPropertyDescriptor(navigator, "mediaDevices");
  const getUserMedia = vi.fn().mockRejectedValue(new DOMException("Permission denied by system", "NotAllowedError"));
  Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: { getUserMedia } });
  const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
  try {
    render(<QrScanner feedback={null} onScan={vi.fn()} onClose={vi.fn()} />);
    expect(await screen.findByText("Camera permission was denied. Allow camera access in your browser and try again.")).toBeInTheDocument();
    expect(screen.queryByText(/Permission denied by system/)).toBeNull();
    await waitFor(() => expect(getUserMedia).toHaveBeenCalledTimes(1));
  } finally {
    warn.mockRestore();
    if (previous) Object.defineProperty(navigator, "mediaDevices", previous);
    else Reflect.deleteProperty(navigator, "mediaDevices");
  }
});
