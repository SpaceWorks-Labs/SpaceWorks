import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, expect, it, vi } from "vitest";
import { CountSection } from "./StocktakeCountSection";
import { LiveAnnouncer } from "../../../components/ui/EmptyState";
import { listenToAnnouncer } from "../../../test/announcer";
import type { Makerspace } from "./shared";

const state = vi.hoisted(() => ({ blind: true, lines: [] as object[], notApplied: [] as number[], countedAgain: [] as object[] }));
vi.mock("./shared", () => ({ useStaffGet: (_key: unknown, path: string) => ({
  data: !path ? undefined : path.includes("/assets") ? { results: [{ id: 2, asset_tag: "DRILL-2", status: "lost" }] } :
    path.includes("/inventory?") ? { results: [{ id: 1, name: "Drill", tracking_mode: "individual" }] } :
    path.includes("/containers?") ? { results: [] } : { id: 7, status: "counting", blind: state.blind, lines: state.lines, not_applied_lines: state.notApplied, counted_again: state.countedAgain },
  isLoading: false,
}) }));
vi.mock("../../../components/ui/QrScanner", () => ({ default: () => null }));
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: request }));

beforeEach(() => { state.blind = true; state.lines = []; state.notApplied = []; state.countedAgain = []; });
// The product field is a type-to-find picker (persona-fx-lending F11), not a native select.
function pickProduct() {
  fireEvent.focus(screen.getByRole("combobox", { name: "Product for asset" }));
  fireEvent.mouseDown(screen.getByRole("option", { name: /Drill/ }));
}

it("hides stored asset condition in a blind count selector", () => {
  render(<QueryClientProvider client={new QueryClient()}>
    <CountSection makerspace={{ id: 1 } as Makerspace} stocktakeId={7} />
  </QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Count type"), { target: { value: "asset" } });
  pickProduct();
  expect(screen.getByRole("option", { name: "DRILL-2" })).toBeInTheDocument();
  expect(screen.queryByRole("option", { name: "DRILL-2 (Lost)" })).not.toBeInTheDocument();
});

it("shows stored asset condition for a normal count", () => {
  state.blind = false;
  render(<QueryClientProvider client={new QueryClient()}>
    <CountSection makerspace={{ id: 1 } as Makerspace} stocktakeId={7} />
  </QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Count type"), { target: { value: "asset" } });
  pickProduct();
  expect(screen.getByRole("option", { name: "DRILL-2 (Lost)" })).toBeInTheDocument();
});

it("keeps completed sessions read-only", () => {
 render(<QueryClientProvider client={new QueryClient()}><CountSection makerspace={{ id: 1 } as Makerspace} stocktakeId={7} readOnly /></QueryClientProvider>);
 expect(screen.queryByRole("button", { name: "Record count" })).not.toBeInTheDocument();
 expect(screen.queryByRole("button", { name: "Start scanning" })).not.toBeInTheDocument();
 expect(screen.getByRole("heading", { name: "Counted so far" })).toBeInTheDocument();
});

it("resolves one scan at a time and announces the result; a failed scan is an alert (UX-B 1.0.0)", async () => {
  let release: (value: unknown) => void = () => {};
  const spy = request.mockReset().mockImplementationOnce(() => new Promise(resolve => { release = resolve; }))
    .mockRejectedValueOnce(new Error("That label belongs to another space."));
  render(<QueryClientProvider client={new QueryClient()}><CountSection makerspace={{ id: 1 } as Makerspace} stocktakeId={7} /></QueryClientProvider>);
  const field = screen.getByLabelText("QR payload");
  fireEvent.change(field, { target: { value: "qr-1" } });
  fireEvent.submit(field.closest("form")!);
  fireEvent.change(field, { target: { value: "qr-2" } });
  fireEvent.submit(field.closest("form")!);
  expect(spy).toHaveBeenCalledTimes(1);
  release({ type: "asset", asset_id: 2, product_id: 1, asset_tag: "DRILL-2" });
  expect(await screen.findByText("Scanned DRILL-2")).toHaveAttribute("role", "status");
  fireEvent.change(field, { target: { value: "qr-3" } });
  fireEvent.submit(field.closest("form")!);
  await waitFor(() => expect(screen.getByText("That label belongs to another space.").closest('[role="alert"]')).not.toBeNull());
});

it("removes a wrong count line before the count is completed (persona-fx-lending F11)", async () => {
  state.lines = [{ id: 31, product: 1, asset: null, expected_quantity: 2, counted_quantity: 5, variance_quantity: 3, condition: "available", container: null, notes: "" }];
  request.mockReset().mockResolvedValue(undefined);
  render(<QueryClientProvider client={new QueryClient()}><CountSection makerspace={{ id: 1 } as Makerspace} stocktakeId={7} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Remove Drill" }));
  await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/stocktakes/7/count-lines/31", { method: "DELETE" }));
});

const countLine = () => JSON.parse(String(request.mock.calls.filter(([path]) => String(path).endsWith("/count-lines")).at(-1)![1].body));
async function scan(payload: string, message: string) {
  const field = screen.getByLabelText("QR payload");
  fireEvent.change(field, { target: { value: payload } });
  fireEvent.submit(field.closest("form")!);
  await screen.findByText(message);
}
function mountCount() {
  render(<QueryClientProvider client={new QueryClient()}><CountSection makerspace={{ id: 1 } as Makerspace} stocktakeId={7} /></QueryClientProvider>);
}

it("records a scanned unit as here and never offers missing or lost for it (screens-02a F1)", async () => {
  request.mockReset().mockResolvedValueOnce({ type: "asset", asset_id: 2, product_id: 1, asset_tag: "DRILL-2" }).mockResolvedValue({});
  mountCount();
  await scan("qr-1", "Scanned DRILL-2");
  expect(screen.getByLabelText("Counted")).toHaveValue("here");
  expect(screen.getByLabelText("Counted")).toBeDisabled();
  expect(within(screen.getByLabelText("Condition")).queryByRole("option", { name: "Lost" })).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Condition"), { target: { value: "available" } });
  fireEvent.click(screen.getByRole("button", { name: "Record count" }));
  await waitFor(() => expect(countLine()).toMatchObject({ asset_id: 2, counted_quantity: 1, scanned: true }));
});

it("counts a picked unit as here by default and can still record it missing", async () => {
  request.mockReset().mockResolvedValue({});
  mountCount();
  fireEvent.change(screen.getByLabelText("Count type"), { target: { value: "asset" } });
  pickProduct();
  fireEvent.change(screen.getByLabelText("Asset"), { target: { value: "2" } });
  expect(screen.getByLabelText("Counted")).toHaveValue("here");
  fireEvent.change(screen.getByLabelText("Counted"), { target: { value: "missing" } });
  fireEvent.click(screen.getByRole("button", { name: "Record count" }));
  await waitFor(() => expect(countLine()).toMatchObject({ asset_id: 2, counted_quantity: 0 }));
  expect(countLine()).not.toHaveProperty("scanned");
});

it("starts the next line as available after a damaged one (screens-02a F3)", async () => {
  request.mockReset().mockResolvedValueOnce({ type: "product", product_id: 1, name: "Drill" }).mockResolvedValue({});
  mountCount();
  await scan("qr-1", "Scanned Drill");
  fireEvent.change(screen.getByLabelText("Condition"), { target: { value: "damaged" } });
  fireEvent.click(screen.getByRole("button", { name: "Record count" }));
  await waitFor(() => expect(countLine()).toMatchObject({ product_id: 1, counted_quantity: 1, condition: "damaged" }));
  await waitFor(() => expect(screen.getByLabelText("Condition")).toHaveValue("available"));
});

const drill = { type: "product", product_id: 1, name: "Drill" };
const saw = { type: "product", product_id: 5, name: "Saw" };
const unit = { type: "asset", asset_id: 2, product_id: 1, asset_tag: "DRILL-2" };
const recordButton = () => screen.getByRole("button", { name: "Record count" });

it("keeps an item scanned while the last line is still saving (screens-02a-r2 F2)", async () => {
  let saved: (value: unknown) => void = () => {};
  request.mockReset().mockImplementation((path: string, init?: RequestInit) => path.endsWith("/count-lines")
    ? new Promise(resolve => { saved = resolve; })
    : Promise.resolve(String(init?.body).includes("qr-b") ? saw : drill));
  mountCount();
  await scan("qr-a", "Scanned Drill");
  fireEvent.click(recordButton());
  await waitFor(() => expect(countLine()).toMatchObject({ product_id: 1 }));
  await scan("qr-b", "Scanned Saw");
  saved({});
  await waitFor(() => expect(recordButton()).toBeEnabled());
  fireEvent.click(recordButton());
  await waitFor(() => expect(countLine()).toMatchObject({ product_id: 5, counted_quantity: 1 }));
});

it("starts the next scanned item clean, and keeps the entries of the same item (screens-02a-r2 F3)", async () => {
  request.mockReset().mockImplementation((_path: string, init?: RequestInit) =>
    Promise.resolve(String(init?.body).includes("qr-b") ? saw : String(init?.body).includes("payload") ? drill : {}));
  mountCount();
  await scan("qr-a", "Scanned Drill");
  fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "7" } });
  fireEvent.change(screen.getByLabelText("Condition"), { target: { value: "damaged" } });
  fireEvent.change(screen.getByLabelText("Line notes"), { target: { value: "Broken chucks" } });
  await scan("qr-a", "Scanned Drill");
  await waitFor(() => expect(screen.getByRole("spinbutton")).toHaveValue(7));
  expect(screen.getByLabelText("Condition")).toHaveValue("damaged");
  await scan("qr-b", "Scanned Saw");
  expect(screen.getByRole("spinbutton")).toHaveValue(1);
  expect(screen.getByLabelText("Condition")).toHaveValue("available");
  expect(screen.getByLabelText("Line notes")).toHaveValue("");
});

it("keeps a damaged unit damaged until the person changes it (screens-02a-r2 F4)", async () => {
  state.blind = false;
  request.mockReset().mockResolvedValueOnce({ ...unit, status: "damaged" }).mockResolvedValue({});
  mountCount();
  await scan("qr-1", "Scanned DRILL-2");
  expect(screen.getByLabelText("Condition")).toHaveValue("damaged");
  expect(screen.getByLabelText("Condition")).toHaveAccessibleDescription("Damaged in the records. Change this only if it works again.");
  fireEvent.click(recordButton());
  await waitFor(() => expect(countLine()).toMatchObject({ asset_id: 2, counted_quantity: 1, condition: "damaged" }));
});

it("asks for the condition of a scanned unit in a blind count, without telling what the records say (screens-02a-r2 F4)", async () => {
  request.mockReset().mockResolvedValueOnce(unit).mockResolvedValue({});
  mountCount();
  await scan("qr-1", "Scanned DRILL-2");
  expect(screen.getByLabelText("Condition")).toHaveValue("");
  expect(recordButton()).toBeDisabled();
  expect(screen.queryByText(/in the records/)).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Condition"), { target: { value: "damaged" } });
  fireEvent.click(recordButton());
  await waitFor(() => expect(countLine()).toMatchObject({ asset_id: 2, condition: "damaged" }));
});

it("asks for the condition of a picked unit that is here in a blind count (screens-02a-r2 F4)", () => {
  mountCount();
  fireEvent.change(screen.getByLabelText("Count type"), { target: { value: "asset" } });
  pickProduct();
  fireEvent.change(screen.getByLabelText("Asset"), { target: { value: "2" } });
  expect(recordButton()).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Counted"), { target: { value: "missing" } });
  expect(recordButton()).toBeEnabled();
});

it("says what was recorded and puts the cursor back in the scan field (screens-02a-r2 F11)", async () => {
  request.mockReset().mockResolvedValueOnce(drill).mockResolvedValue({});
  mountCount();
  await scan("qr-a", "Scanned Drill");
  fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "7" } });
  recordButton().focus();
  fireEvent.click(recordButton());
  expect(await screen.findByText("Recorded: Drill, 7")).toHaveAttribute("role", "status");
  await waitFor(() => expect(screen.getByLabelText("QR payload")).toHaveFocus());
});

it("names a recorded unit and leaves the cursor where the person is typing (screens-02a-r2 F11)", async () => {
  let saved: (value: unknown) => void = () => {};
  request.mockReset().mockImplementation(() => new Promise(resolve => { saved = resolve; }));
  mountCount();
  fireEvent.change(screen.getByLabelText("Count type"), { target: { value: "asset" } });
  pickProduct();
  fireEvent.change(screen.getByLabelText("Asset"), { target: { value: "2" } });
  fireEvent.change(screen.getByLabelText("Counted"), { target: { value: "missing" } });
  fireEvent.click(recordButton());
  await waitFor(() => expect(request).toHaveBeenCalled());
  screen.getByLabelText("Line notes").focus();
  saved({});
  expect(await screen.findByText("Recorded: DRILL-2, missing")).toBeInTheDocument();
  expect(screen.getByLabelText("Line notes")).toHaveFocus();
});

// aud-a11y-r2 F11: the same label scanned twice is heard twice; the note is cleared when a scan starts.
it("announces a second scan of the same item again", async () => {
  request.mockReset().mockResolvedValue({ type: "asset", asset_id: 2, product_id: 1, asset_tag: "DRILL-2" });
  render(<LiveAnnouncer><QueryClientProvider client={new QueryClient()}><CountSection makerspace={{ id: 1 } as Makerspace} stocktakeId={7} /></QueryClientProvider></LiveAnnouncer>);
  const log = listenToAnnouncer();
  // The empty states are read once on load as well; only the scan results matter here.
  const scans = () => log.said.filter(text => text.startsWith("Scanned"));
  const field = screen.getByLabelText("QR payload");
  fireEvent.change(field, { target: { value: "qr-1" } });
  fireEvent.submit(field.closest("form")!);
  await waitFor(() => expect(scans()).toEqual(["Scanned DRILL-2"]));
  fireEvent.change(field, { target: { value: "qr-1" } });
  fireEvent.submit(field.closest("form")!);
  await waitFor(() => expect(scans()).toEqual(["Scanned DRILL-2", "Scanned DRILL-2"]));
});

it("marks the lines that were not applied on a finished count (screens-02a-r4 F3)", () => {
  const line = (id: number) => ({ id, product: 1, asset: null, expected_quantity: 5, counted_quantity: 3, variance_quantity: -2, condition: "available", container: null, notes: "" });
  state.lines = [line(31), line(32)]; state.notApplied = [32];
  render(<QueryClientProvider client={new QueryClient()}><CountSection makerspace={{ id: 1 } as Makerspace} stocktakeId={7} readOnly /></QueryClientProvider>);
  expect(screen.getAllByText("Not applied, count again")).toHaveLength(1);
  expect(screen.getByText(/^Some lines were not applied/)).toBeInTheDocument();
});

it("says when a line that was not applied was counted again (screens-02a-r5 F5)", () => {
  const line = (id: number) => ({ id, product: 1, asset: null, expected_quantity: 5, counted_quantity: 3, variance_quantity: -2, condition: "available", container: null, notes: "" });
  state.lines = [line(31), line(32)]; state.notApplied = [31, 32]; state.countedAgain = [{ line_id: 32, counted_at: "2026-12-20T12:00:00Z" }];
  const page = () => <QueryClientProvider client={new QueryClient()}><CountSection makerspace={{ id: 1, timezone: "UTC" } as Makerspace} stocktakeId={7} readOnly /></QueryClientProvider>;
  const view = render(page());
  expect(screen.getAllByText("Not applied, count again")).toHaveLength(1);
  expect(screen.getByText(/^Not applied\. Counted again on .*2026/)).toBeInTheDocument();
  expect(screen.getByText(/^Some lines were not applied/)).toBeInTheDocument();
  state.countedAgain = [31, 32].map(line_id => ({ line_id, counted_at: "2026-12-20T12:00:00Z" }));
  view.rerender(page());
  expect(screen.queryByText("Not applied, count again")).not.toBeInTheDocument();
  expect(screen.queryByText(/^Some lines were not applied/)).not.toBeInTheDocument();
});

it("r4 F2: an emptied count is refused at the box, never recorded as 0 units; a typed 0 is recorded", async () => {
  request.mockReset().mockResolvedValue({});
  mountCount();
  fireEvent.focus(screen.getByRole("combobox", { name: "Product" }));
  fireEvent.mouseDown(screen.getByRole("option", { name: /Drill/ }));
  const counted = screen.getByRole("spinbutton", { name: /Counted/ });
  fireEvent.change(counted, { target: { value: "" } });
  expect(counted).toHaveAccessibleDescription("Enter a number.");
  const record = screen.getByRole("button", { name: "Record count" });
  expect(record).toBeDisabled();
  fireEvent.click(record);
  expect(request.mock.calls.filter(([path]) => String(path).endsWith("/count-lines"))).toEqual([]);
  fireEvent.change(counted, { target: { value: "0" } });
  fireEvent.click(screen.getByRole("button", { name: "Record count" }));
  await waitFor(() => expect(countLine()).toMatchObject({ product_id: 1, counted_quantity: 0 }));
});
