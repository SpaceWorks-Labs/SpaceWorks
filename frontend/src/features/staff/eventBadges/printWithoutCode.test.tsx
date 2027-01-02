import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
const { printNodes, writeBarcode, staffRequest } = vi.hoisted(() => ({ printNodes: vi.fn(async () => "printed"), writeBarcode: vi.fn(), staffRequest: vi.fn() }));
vi.mock("zxing-wasm/writer", () => ({ setZXingModuleOverrides: vi.fn(), writeBarcode }));
vi.mock("../../../components/card-print", async original => ({ ...await original<object>(), printNodes }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest, staffRequestBlob: vi.fn(async () => new Blob()) }));
import { BadgeCanvas } from "./BadgeCanvas";
import { BulkBadgesPanel } from "./BulkBadgesPanel";
import { DeskPrintSheet } from "./DeskPrintSheet";
import { compileBadge } from "./badgeCompile";
import { defaultSettings } from "./badgeNormalize";
import type { DeskBadge, DeskBundle } from "./deskBadgeApi";

const settings = defaultSettings("Build Night", "Tinkerspace");
const document = { front: { page_width_mm: settings.widthMm, page_height_mm: settings.heightMm, layers: compileBadge(settings).layers } };
const badge = { registration_id: 7, card_id: null, name: "Priya Raman", role: "attendee", role_label: "Attendee", team: "", crew_kind: "", answers: {},
  photo_card_id: null, provisional: false, status: "attended", checkin_payload: "ticket-7" } as DeskBadge;
const bundle = { roles: { attendee: "a" }, logos: {}, designs: { a: { design_id: 1, revision: 1, stock: "4x6", settings, document } } } as unknown as DeskBundle;
beforeEach(() => { vi.useFakeTimers({ shouldAdvanceTime: true }); printNodes.mockClear(); writeBarcode.mockReset(); writeBarcode.mockRejectedValue(new Error("no writer")); staffRequest.mockReset(); });
afterEach(() => { vi.useRealTimers(); });

it("draws the look-alike pattern only while designing, never for a real badge (F11)", () => {
  const { container, rerender } = render(<BadgeCanvas settings={settings} values={{}} pxPerMm={2} designId={1} qrValue="ticket-7" />);
  expect(container.querySelector("[data-qr-pending]")).not.toBeNull();
  expect(container.querySelector("svg[viewBox='0 0 21 21']")).toBeNull();
  rerender(<BadgeCanvas settings={settings} values={{}} pxPerMm={2} designId={1} />);
  expect(container.querySelector("svg[viewBox='0 0 21 21']")).not.toBeNull();
});

it("stops at the desk when the code cannot be drawn, and records no print (F11)", async () => {
  const printed = vi.fn();
  render(<DeskPrintSheet badge={badge} bundle={bundle} onPrinted={printed} onSkip={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: /Print badge/ }));
  await act(() => vi.advanceTimersByTimeAsync(2500));
  expect(screen.getByRole("alert")).toHaveTextContent(/nothing was printed/);
  expect(printNodes).not.toHaveBeenCalled(); expect(printed).not.toHaveBeenCalled();
});

it("stops a bulk print with missing codes and says how many (F11)", async () => {
  staffRequest.mockImplementation(async (path: string) => path.includes("/badges/desk?") ? { ...bundle, badges: [badge] } : []);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><BulkBadgesPanel makerspaceId={3} eventId={9} canPrint /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Print from this browser" }));
  await act(() => vi.advanceTimersByTimeAsync(9000));
  expect(screen.getByRole("alert")).toHaveTextContent("The check-in code of 1 badge could not be drawn, so nothing was printed.");
  expect(printNodes).not.toHaveBeenCalled();
});

it("says when no design is published instead of printing nothing (F11)", async () => {
  staffRequest.mockImplementation(async (path: string) => path.includes("/badges/desk?") ? { roles: {}, designs: {}, logos: {}, badges: [badge] } : []);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><BulkBadgesPanel makerspaceId={3} eventId={9} canPrint /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Print from this browser" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("No badge design is published for this event yet.");
});
