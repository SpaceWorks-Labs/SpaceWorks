import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { PublicToolScanPanel } from "./PublicToolScanPanel";

const { checkout, upload, presign } = vi.hoisted(() => ({
  checkout: vi.fn(), upload: vi.fn().mockResolvedValue(undefined), presign: vi.fn().mockResolvedValue({ evidence_id: 41 }),
}));
vi.mock("./api", async original => ({ ...await original<typeof import("./api")>(), publicToolCheckout: checkout,
  publicToolChecklist: vi.fn().mockResolvedValue({ components: [] }) }));
vi.mock("./selfCheckoutApi", async original => ({ ...await original<typeof import("./selfCheckoutApi")>(),
  requestPublicEvidenceUpload: presign, uploadPublicEvidenceFile: upload }));

it("keeps the scan intact while checkout is pending and explains a product QR refusal", async () => {
  let fail!: (error: Error) => void;
  checkout.mockImplementationOnce(() => new Promise((_resolve, reject) => { fail = reject; }));
  render(<QueryClientProvider client={new QueryClient()}><PublicToolScanPanel makerspaceSlug="lab" /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Issue photo"), { target: { files: [new File(["bytes"], "drill.jpg", { type: "image/jpeg" })] } });
  await screen.findByText("Photo uploaded");
  fireEvent.change(screen.getByLabelText("Or type the code on the label"), { target: { value: "tool-code" } });
  fireEvent.click(screen.getByRole("button", { name: "Use code" }));
  const submit = screen.getByRole("button", { name: "Check out" });
  await waitFor(() => expect(submit).toBeEnabled());
  fireEvent.click(submit);
  await waitFor(() => expect(checkout).toHaveBeenCalledTimes(1));
  expect(screen.getByRole("button", { name: "Clear scan" })).toBeDisabled();
  expect(screen.getByRole("radio", { name: "Return" })).toBeDisabled();
  fail(new StructuredApiError(400, { code: "asset_qr_required", detail: "Asset required" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Scan the sticker on the tool itself.");
});
