import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { FileInput } from "./FileInput";
import type { Question } from "./types";

const question: Question = { id: "document", label: "Supporting file", type: "file",
  file: { purpose: "stage_form_file", mime_types: ["image/heic", "application/pdf"], max_files: 2, max_bytes_each: 10485760 } };

it("constrains the picker and shows the typed rejection", async () => {
  const upload = vi.fn().mockRejectedValue(new StructuredApiError(400, {
    code: "stage_file_type_unsupported", detail: "Choose a supported document.",
  }));
  render(<FileInput question={question} value={[]} onChange={vi.fn()} upload={upload} />);
  const input = screen.getByLabelText("Supporting file");
  expect(input).toHaveAttribute("accept", "image/heic,.heic,.heif,application/pdf,.pdf");
  fireEvent.change(input, { target: { files: [new File(["x"], "document.txt")] } });
  expect(await screen.findByRole("alert")).toHaveTextContent("Choose a supported document.");
});

it("names the file and the corresponding open and remove actions", () => {
  render(<FileInput question={question} onChange={vi.fn()} openFile={vi.fn()}
    value={[{ asset_id: 1, generation: 1, sha256: "a".repeat(64), filename: "receipt.pdf" }]} />);
  expect(screen.getByText("receipt.pdf")).toBeVisible();
  expect(screen.getByRole("button", { name: "Open receipt.pdf" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Remove receipt.pdf" })).toBeVisible();
});
