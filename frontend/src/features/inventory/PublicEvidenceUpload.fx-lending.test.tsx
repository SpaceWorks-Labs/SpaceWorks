import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PublicEvidenceUpload } from "./PublicEvidenceUpload";

vi.mock("./selfCheckoutApi", async original => ({
  ...(await original<object>()),
  requestPublicEvidenceUpload: vi.fn().mockResolvedValue({ evidence_id: 4, upload_url: "https://s/x", method: "PUT", headers: {}, fields: {} }),
  uploadPublicEvidenceFile: vi.fn().mockRejectedValue(new TypeError("Failed to fetch")),
}));

it("turns a dropped photo upload into a way forward, not a raw error (persona-fx-lending F13)", async () => {
  render(<PublicEvidenceUpload slug="lab" evidenceType="return" onUploaded={vi.fn()} />);
  const input = document.querySelector("input[type=file]") as HTMLInputElement;
  fireEvent.change(input, { target: { files: [new File(["x"], "tool.jpg", { type: "image/jpeg" })] } });
  expect(await screen.findByText("The photo did not upload. Check the connection, then take or choose the photo again.")).toBeVisible();
  expect(screen.queryByText("Failed to fetch")).toBeNull();
});
