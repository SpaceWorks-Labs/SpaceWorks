import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { GuestDataRequests } from "./GuestDataRequests";

vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), staffRequest: vi.fn() }));

// Decision 2363: the erasure request of a guest without a membership can be recorded from the guest list.
it("asks for nothing until it is opened, then records an erasure request for the guest", async () => {
  vi.mocked(staffRequest).mockResolvedValue({ can_download: true, can_record_erasure: true, latest: null, latest_reason: "", person_link: "" });
  render(<QueryClientProvider client={new QueryClient()}><GuestDataRequests makerspaceId={7} userId={5} name="Ada" /></QueryClientProvider>);
  expect(staffRequest).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Data requests of Ada" }));
  fireEvent.click(await screen.findByRole("button", { name: "Record an erasure request" }));
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "Asked at the desk" } });
  fireEvent.click(screen.getByRole("button", { name: "Record request" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/members/5/erasure-request",
    { method: "POST", body: JSON.stringify({ reason: "Asked at the desk" }) }));
});
