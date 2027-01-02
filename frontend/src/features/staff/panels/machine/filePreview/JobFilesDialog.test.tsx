import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { JobFilesDialog } from "./JobFilesDialog";

it("names a legacy attachment with no filename and identifies its download button", () => {
  render(<JobFilesDialog title="Job" onClose={vi.fn()} files={[{
    id: 81, kind: "attachment", original_filename: "", content_type: "application/octet-stream",
    size_bytes: 20, created_at: "2026-01-01", attached_at: "2026-01-01",
  }]} />);

  expect(screen.getByText("Attachment #81")).toBeVisible();
  expect(screen.getByRole("button", { name: "Download Attachment #81" })).toBeVisible();
});
