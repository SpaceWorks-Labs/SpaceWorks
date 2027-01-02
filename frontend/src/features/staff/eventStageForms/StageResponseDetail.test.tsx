import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { StageResponseDetail } from "./StageResponseDetail";
import organizerResponse from "./StageResponseDetail.contract.json";

const { staffRequest, saveStaffDownload } = vi.hoisted(() => ({
  staffRequest: vi.fn(),
  saveStaffDownload: vi.fn(),
}));
vi.mock("../../../lib/api/requests", async original => ({
  ...await original<object>(), staffRequest, saveStaffDownload,
}));

it("renders the organizer serializer payload and downloads from its selected revision", async () => {
  // The backend contract test compares this snapshot with the real organizer serializer output.
  staffRequest.mockResolvedValue(organizerResponse);
  saveStaffDownload.mockResolvedValue(undefined);
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={queryClient}>
    <StageResponseDetail scope={{ actorId: 3, makerspaceId: 5, eventId: organizerResponse.event_id }}
      responseId={organizerResponse.response_id} />
  </QueryClientProvider>);

  expect(await screen.findByText("Submitted revision 1")).toBeInTheDocument();
  expect(staffRequest).toHaveBeenCalledWith("/admin/events/41/stage-responses/44/", expect.anything());
  fireEvent.click(screen.getByRole("button", { name: "Download disclosed file 1" }));
  await waitFor(() => expect(saveStaffDownload).toHaveBeenCalledWith(
    "/admin/events/41/stage-files/91/download/?response_revision=1", "stage-file-91", expect.objectContaining({ cache: "no-store" }),
  ));
});
