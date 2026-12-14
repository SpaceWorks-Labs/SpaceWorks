import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { EMPTY_SCOPE } from "../notificationDestinationTypes";
import { DestinationRow } from "./DestinationRow";

vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: vi.fn() }));

it("names the channel and the scope in words, never the raw channel code (UX-B 1.0.0)", () => {
  const destination = { id: 1, label: "Ops room", channel: "webhook", credential_set: true, is_active: true,
    scope: { machine_ids: [1], machine_type_ids: [2], category_ids: [] } };
  render(<QueryClientProvider client={new QueryClient()}>
    <DestinationRow {...({ basePath: "/x", destination, makerspaceId: 7, onDelete: () => {}, options: { machines: [], machine_types: [], categories: [] } } as unknown as Parameters<typeof DestinationRow>[0])} />
  </QueryClientProvider>);
  expect(screen.getByText("Signed webhook")).toBeInTheDocument();
  expect(screen.queryByText("webhook")).toBeNull();
  expect(screen.getByText("Limited to 2 machines, types or categories")).toBeInTheDocument();
});

it.each([true, false])("puts the room status only after an explicit change (%s)", async (toggle) => {
  const request = vi.mocked(staffRequest);
  request.mockClear();
  const destination = { id: 4, label: "Ops", channel: "slack" as const, credential_set: true, is_active: true,
    telegram_chat_id: "", signing_secret_set: false, scope: EMPTY_SCOPE, payload_version: 1 as const, created_at: "", updated_at: "" };
  request.mockResolvedValue({ ...destination, label: "Operations", is_active: false });
  render(<QueryClientProvider client={new QueryClient()}><DestinationRow basePath="/rooms" destination={destination} makerspaceId={7}
    onDelete={() => {}} options={{ machines: [], machineTypes: [], categories: [] }} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  fireEvent.change(screen.getByLabelText("Room name"), { target: { value: "Operations" } });
  if (toggle) fireEvent.click(screen.getByLabelText("Deliver to this room"));
  fireEvent.click(screen.getByRole("button", { name: "Save room" }));
  await waitFor(() => expect(request).toHaveBeenCalledTimes(1));
  const [path, init] = request.mock.calls[0];
  expect(path).toBe("/rooms/4");
  expect(init?.method).toBe("PUT");
  expect(JSON.parse(String(init?.body))).toEqual({ channel: "slack", label: "Operations", telegram_chat_id: "",
    payload_version: 1, scope: EMPTY_SCOPE, ...(toggle ? { is_active: false } : {}) });
});
