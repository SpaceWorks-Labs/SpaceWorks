import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

// UIUX-AUDIT-1.0.0 (UX-A). P0: the catalogue's scan panel never sent kit counts, so every kit tool's
// checkout or return was refused with a 400 the member could not fix. P1: after a checkout the old
// scan stayed armed (a second checkout of the same tool was one photo away), and a checkout's result
// or refusal stayed on screen in Return mode.
const api = vi.hoisted(() => ({ publicToolCheckout: vi.fn(), publicToolReturn: vi.fn(), publicToolChecklist: vi.fn(),
  requestPublicEvidenceUpload: vi.fn(), uploadPublicEvidenceFile: vi.fn() }));
vi.mock("./api", async () => ({ ...(await vi.importActual<typeof import("./api")>("./api")),
  publicToolCheckout: api.publicToolCheckout, publicToolReturn: api.publicToolReturn, publicToolChecklist: api.publicToolChecklist }));
vi.mock("./selfCheckoutApi", async () => ({ ...(await vi.importActual<typeof import("./selfCheckoutApi")>("./selfCheckoutApi")),
  requestPublicEvidenceUpload: api.requestPublicEvidenceUpload, uploadPublicEvidenceFile: api.uploadPublicEvidenceFile }));
vi.mock("../../components/ui/QrScanner", () => ({
  default: ({ onScan }: { onScan: (value: string) => void }) => <button type="button" onClick={() => onScan("kit-qr")}>Fake scan</button>,
}));

import { StructuredApiError } from "../../lib/api";
import { PublicToolScanPanel } from "./PublicToolScanPanel";

const KIT = { components: [{ key: "bits", label: "Drill bits", quantity: 6, owner_label: "Drill kit" }] };

async function photoAndScan() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <PublicToolScanPanel makerspaceSlug="lab" /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Issue photo"), { target: { files: [new File(["x"], "kit.jpg", { type: "image/jpeg" })] } });
  await screen.findByText("Photo uploaded");
  fireEvent.click(screen.getByRole("button", { name: "Scan QR with camera" }));
  fireEvent.click(screen.getByRole("button", { name: "Fake scan" }));
}

beforeEach(() => {
  vi.clearAllMocks();
  api.requestPublicEvidenceUpload.mockResolvedValue({ evidence_id: 41 });
  api.uploadPublicEvidenceFile.mockResolvedValue(undefined);
  api.publicToolCheckout.mockResolvedValue({ status: "checked_out", public_token: "tok", items: [{ product_name: "Drill kit", quantity: 1 }] });
});

it("asks for the kit counts and sends them with the checkout", async () => {
  api.publicToolChecklist.mockResolvedValue(KIT);
  await photoAndScan();
  const count = await screen.findByLabelText(/Drill kit: Drill bits/);
  expect(screen.getByRole("button", { name: "Check out" })).toBeDisabled();
  expect(screen.getByText("Count each kit component.")).toBeVisible();
  fireEvent.change(count, { target: { value: "6" } });
  await waitFor(() => expect(screen.getByRole("button", { name: "Check out" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "Check out" }));
  await waitFor(() => expect(api.publicToolCheckout).toHaveBeenCalledWith("lab", expect.objectContaining({
    payload: "kit-qr", evidence_id: 41, kit_checklist: [{ key: "bits", present: 6 }] })));
});

it("clears the spent scan after a checkout, so the same tool is not checked out twice", async () => {
  api.publicToolChecklist.mockResolvedValue({ components: [] });
  await photoAndScan();
  await waitFor(() => expect(screen.getByRole("button", { name: "Check out" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "Check out" }));
  expect(await screen.findByRole("heading", { name: "Checked out: Drill kit" })).toBeVisible();
  expect(screen.queryByText("Tool scanned")).toBeNull();
  expect(screen.getByRole("button", { name: "Scan QR with camera" })).toBeVisible();
});

it("does not carry a checkout refusal or result into Return mode", async () => {
  api.publicToolChecklist.mockResolvedValue({ components: [] });
  api.publicToolCheckout.mockRejectedValue(new StructuredApiError(409, { detail: "This tool is already out." }));
  await photoAndScan();
  await waitFor(() => expect(screen.getByRole("button", { name: "Check out" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "Check out" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("This tool is already out.");
  fireEvent.click(screen.getByRole("radio", { name: "Return" }));
  expect(screen.queryByText("This tool is already out.")).toBeNull();
});

it("takes a typed code when there is no camera, and checks out with it", async () => {
  api.publicToolChecklist.mockResolvedValue({ components: [] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <PublicToolScanPanel makerspaceSlug="lab" /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Issue photo"), { target: { files: [new File(["x"], "kit.jpg", { type: "image/jpeg" })] } });
  await screen.findByText("Photo uploaded");
  expect(screen.getByRole("button", { name: "Use code" })).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Or type the code on the label"), { target: { value: "  TOOL-42  " } });
  fireEvent.click(screen.getByRole("button", { name: "Use code" }));
  expect(screen.getByText("Tool scanned")).toBeVisible();
  await waitFor(() => expect(screen.getByRole("button", { name: "Check out" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "Check out" }));
  await waitFor(() => expect(api.publicToolCheckout).toHaveBeenCalledWith("lab", expect.objectContaining({ payload: "TOOL-42" })));
});
