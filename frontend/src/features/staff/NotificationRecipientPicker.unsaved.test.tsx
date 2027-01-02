import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { NotificationRecipientPicker } from "./NotificationRecipientPicker";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", () => ({ staffRequest }));
vi.mock("./NotificationDestinations", () => ({ useScopeOptions: () => ({ machineTypes: [], machines: [], categories: [] }), ScopePicker: () => null }));

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockResolvedValue({ delegated: false, features: [{ key: "payments", events: ["charge_raised", "payment_received"] }],
    roles: [{ id: 4, name: "Treasurer" }], members: [], rules: [], managed_policy_markers: [] });
});
const puts = () => staffRequest.mock.calls.filter(([, options]) => options?.method === "PUT");
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><NotificationRecipientPicker makerspaceId={7} /></QueryClientProvider>);

it("never carries one event's unsaved recipients to another event (screens-01b F4)", async () => {
  show();
  const event = await screen.findByRole("combobox", { name: "Event" });
  fireEvent.click(screen.getByRole("button", { name: "Add recipient" }));
  fireEvent.change(screen.getByRole("combobox", { name: "Recipient 1 role" }), { target: { value: "4" } });
  fireEvent.change(event, { target: { value: "payment_received" } });

  const dialog = screen.getByRole("dialog", { name: "Leave without saving?" });
  expect(event).toHaveValue("charge_raised");
  fireEvent.click(within(dialog).getByRole("button", { name: "Discard changes" }));
  await waitFor(() => expect(event).toHaveValue("payment_received"));
  // The new event starts from its own saved recipients: nothing to save, nothing sent.
  expect(screen.queryByRole("combobox", { name: "Recipient 1 role" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Save changes" })).toBeNull();
  expect(puts()).toHaveLength(0);
});

it("cannot save a recipient whose role was never chosen (F13)", async () => {
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Add recipient" }));
  expect(screen.getByText("Choose a role or a member for every recipient to save.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(puts()).toHaveLength(0);
  fireEvent.change(screen.getByRole("combobox", { name: "Recipient 1 role" }), { target: { value: "4" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(puts()).toHaveLength(1));
  expect(JSON.parse(String(puts()[0][1].body))).toMatchObject({ event: "charge_raised", rules: [{ role_id: 4, user_id: null }] });
});
