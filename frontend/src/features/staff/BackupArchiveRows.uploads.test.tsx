import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { BackupArchiveRows } from "./BackupArchiveRows";
import type { BackupArchive } from "./backupApi";

it("says how many uploads were still being checked", () => {
  const row = { id: "a", scope: "makerspace", status: "available", created_at: "2027-01-02T00:00:00Z",
    size_bytes: 1, failure_detail: "", uploads_still_checked: 2 } as unknown as BackupArchive;
  render(<BackupArchiveRows rows={[row]} onDownload={() => undefined} />);
  expect(screen.getByText("2 uploads were still being checked and are not in it.")).toBeTruthy();
});
