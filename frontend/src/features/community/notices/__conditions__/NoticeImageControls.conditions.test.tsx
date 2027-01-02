import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { staffRequest, staffRequestBlob, StructuredApiError } from "../../../../lib/api";
import type { StaffNotice } from "../api";
import { NoticeImageControls } from "../NoticeImageControls";

vi.mock("../../../../lib/api", async (original) => ({
  ...(await original<typeof import("../../../../lib/api")>()), staffRequest: vi.fn(), staffRequestBlob: vi.fn(),
}));

it("confirms a picture replacement and keeps the notice unchanged when cancelled", async () => {
  const notice: StaffNotice = {
    id: 5, title: "Laser back", body: "", link_url: "", link_label: "", pinned: false,
    starts_at: "2026-11-18T00:00:00Z", ends_at: null, has_image: true, image_alt: "Previous picture", audience: "members",
    status: "live", removed_at: null, announced_at: null, created_at: "2026-11-18T00:00:00Z",
    updated_at: "2026-11-18T00:00:00Z", created_by_name: "Ada", dismissed_count: 0,
  };
  vi.mocked(staffRequestBlob).mockRejectedValue(new StructuredApiError(404, { code: "not_found" }));
  vi.mocked(staffRequest).mockResolvedValue({});
  const changed = vi.fn();
  render(<QueryClientProvider client={new QueryClient()}>
    <NoticeImageControls makerspaceId={3} notice={notice} onChanged={changed} />
  </QueryClientProvider>);
  const file = new File(["image"], "new.png", { type: "image/png" });
  fireEvent.change(screen.getByLabelText("Replace picture (optional)"), { target: { files: [file] } });
  fireEvent.change(screen.getByLabelText("Picture description"), { target: { value: "Laser head" } });
  const upload = screen.getByRole("button", { name: "Upload picture" });
  fireEvent.click(upload);
  const dialog = within(screen.getByRole("dialog", { name: "Replace picture" }));
  expect(dialog.getByText("The new picture replaces the one displayed on this notice.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  expect(staffRequest).not.toHaveBeenCalled();
  expect(changed).not.toHaveBeenCalled();
  fireEvent.click(upload);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Replace picture" }));
  await waitFor(() => expect(changed).toHaveBeenCalledTimes(1));
  expect(staffRequest).toHaveBeenCalledTimes(1);
  const [path, options] = vi.mocked(staffRequest).mock.calls[0]!;
  expect(path).toBe("/admin/makerspaces/3/space-notices/5/image");
  expect(options?.method).toBe("POST");
  const body = options?.body as FormData;
  expect(Array.from(body.keys())).toEqual(["file", "alt_text"]);
  expect(body.get("file")).toMatchObject({ name: "new.png", type: "image/png", size: 5 });
  expect(body.get("alt_text")).toBe("Laser head");
});
