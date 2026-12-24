import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));

import { ClosedNoticeSettings } from "./ClosedNoticeSettings";
import { renderStaffPanel } from "./staffPanelTestkit";

it("keeps the typed notice when changed data arrives (screens-01a-r2 F6)", async () => {
  staffRequest.mockResolvedValue({ public_closed_notice: "Closed", public_reopens_on: null });
  const { client } = renderStaffPanel(<ClosedNoticeSettings makerspaceId={4} />);
  const notice = await screen.findByLabelText("Notice");
  fireEvent.change(notice, { target: { value: "Closed for the holidays" } });
  staffRequest.mockResolvedValue({ public_closed_notice: "Closed today", public_reopens_on: "2026-12-28" });
  await act(() => client.refetchQueries({ queryKey: ["closed-notice", 4] }));
  await waitFor(() => expect(client.getQueryData(["closed-notice", 4])).toMatchObject({ public_closed_notice: "Closed today" }));
  expect(notice).toHaveValue("Closed for the holidays");
  fireEvent.click(screen.getByRole("button", { name: "Discard" }));
  expect(notice).toHaveValue("Closed today");
});
