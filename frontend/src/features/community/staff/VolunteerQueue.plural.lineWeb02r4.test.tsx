/** Line-web-02-r4 F9: the import message has a real plural, in a status node that exists before the message. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { VolunteerQueue } from "./VolunteerQueue";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));

it("says one shift entry, in the same status node", async () => {
  const hours = "/admin/makerspaces/3/volunteer-hours";
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === hours + "/import-event-shifts" && options?.method === "POST") return { created: 1 };
    if (!options) return { count: 0, next: null, previous: null, results: [] };
    throw new Error("Unexpected request: " + path);
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <VolunteerQueue makerspaceId={3} /></QueryClientProvider>);
  const button = screen.getByRole("button", { name: "Offer verified event shifts" });
  await waitFor(() => expect(button).toBeEnabled());
  const status = screen.getAllByRole("status").find(node => node.textContent === "");
  expect(status).toBeDefined();
  fireEvent.click(button);
  await waitFor(() => expect(status).toHaveTextContent("1 shift entry added for approval."));
  expect(status).toBeInTheDocument();
});
