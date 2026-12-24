import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { EventRecipients } from "./NotificationRecipientEvent";
import type { RecipientRulesResponse } from "./notificationDestinationTypes";

vi.mock("./NotificationDestinations", () => ({ ScopePicker: () => null, useScopeOptions: vi.fn() }));

const data = (can_edit?: boolean): RecipientRulesResponse => ({ delegated: false, can_edit, features: [{ key: "bookings", events: ["restored"] }],
  roles: [{ id: 2, name: "Handover", slug: "handover" }], members: [],
  rules: [{ id: 1, feature: "bookings", event: "restored", kind: "role", role_id: 2, user_id: null, scope: { machine_type_ids: [], machine_ids: [], category_ids: [] } }] as RecipientRulesResponse["rules"],
  managed_policy_markers: [{ feature: "bookings", event: "restored", count: 1 }], scope_options: { machine_types: [], machines: [], categories: [] } });
const show = (canEdit?: boolean) => render(<QueryClientProvider client={new QueryClient()}>
  <EventRecipients data={data(canEdit)} delegated={false} event="restored" feature="bookings" makerspaceId={7} path="/x"
    options={{ machineTypes: [], machines: [], categories: [] } as unknown as Parameters<typeof EventRecipients>[0]["options"]} />
</QueryClientProvider>);

it("is read-only, with the reason, for staff limited to a unit (decision 2252)", () => {
  show(false);
  expect(screen.getByText("Your access is limited to part of this space, so you can read these settings but not change them.")).toBeVisible();
  expect(screen.getByText("More people are told about this event. They are outside your part of the space, so they are not shown.")).toBeVisible();
  for (const control of [...screen.getAllByRole("button"), ...screen.getAllByRole("combobox")]) expect(control).toBeDisabled();
});

it("stays editable for whole-space staff", () => {
  show(true);
  expect(screen.getByRole("button", { name: "Add recipient" })).toBeEnabled();
  expect(screen.queryByText(/limited to part of this space/)).not.toBeInTheDocument();
});
