import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../../../../lib/api";
import { ApprovalLevels } from "../ApprovalLevels";

vi.mock("../../../../../lib/api", async original => ({ ...await original<object>(), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset();  });

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>), client, invalidate };
}

const path = "/admin/makerspaces/3/card-approval-levels";
const key = ["card-approval-levels", 3];
const levels = {
  groups: [{ group: "membership", available: true, default: false, space: null }, { group: "event", available: false, default: true, space: null }],
  organisations: [{ id: 7, name: "Library", membership: null, event: null }],
};

it("saves the space and organisation overrides and invalidates the affected designer data", async () => {
  const savedSpace = { ...levels, groups: [{ ...levels.groups[0], space: true }, levels.groups[1]] };
  const savedOrg = { ...savedSpace, organisations: [{ ...levels.organisations[0], membership: false }] };
  let finish!: (value: typeof savedSpace) => void;
  request.mockResolvedValueOnce(levels).mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }))
    .mockResolvedValueOnce(savedOrg);
  const { client, invalidate } = mount(<ApprovalLevels makerspaceId={3} />);
  const space = await screen.findByRole("combobox", { name: /Member and programme cards, this space/ });
  expect(space).toHaveValue("inherit");
  fireEvent.change(space, { target: { value: "on" } });
  await waitFor(() => expect(space).toBeDisabled());
  expect(request.mock.calls).toEqual([[path], [path, { method: "PUT", body: JSON.stringify({ group: "membership", required: true }) }]]);
  finish(savedSpace);
  await waitFor(() => expect(space).toBeEnabled());
  expect(space).toHaveValue("on");
  const org = within(screen.getByText("Library").closest("li")!).getByRole("combobox", { name: /Member and programme cards/ });
  fireEvent.change(org, { target: { value: "off" } });
  await waitFor(() => expect(org).toHaveValue("off"));
  expect(request).toHaveBeenLastCalledWith(path, { method: "PUT", body: JSON.stringify({ group: "membership", organization_id: 7, required: false }) });
  expect(client.getQueryData(key)).toEqual(savedOrg);
  for (const queryKey of [["member-card-settings", 3], ["card-design"]]) {
    expect(invalidate).toHaveBeenCalledWith({ queryKey });
  }
});

it("shows no controls for card kinds that are switched off", async () => {
  request.mockResolvedValue({ ...levels, groups: levels.groups.map(row => ({ ...row, available: false })) });
  mount(<ApprovalLevels makerspaceId={3} />);
  expect(await screen.findByText("Card designs are switched off here.")).toBeVisible();
  expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
  expect(request).toHaveBeenCalledExactlyOnceWith(path);
});

it.each([
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [400, "invalid", "This kind of card is switched off for this space.", "This kind of card is switched off for this space."],
] as const)("leaves the prior approval level after a %s %s write refusal", async (status, code, detail, message) => {
  request.mockResolvedValueOnce(levels).mockRejectedValueOnce(new StructuredApiError(status, { code, detail }));
  const { client, invalidate } = mount(<ApprovalLevels makerspaceId={3} />);
  const select = await screen.findByRole("combobox", { name: /Member and programme cards, this space/ });
  fireEvent.change(select, { target: { value: "on" } });
  expect(await screen.findByText(message)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(select).toHaveValue("inherit");
  expect(screen.queryByRole("button", { name: /retry|try again/i })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it("offers Retry after a 503 approval-level read outage", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Approval levels unavailable." })).mockResolvedValueOnce(levels);
  const { client } = mount(<ApprovalLevels makerspaceId={3} />);
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(client.getQueryState(key)?.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(retry);
  expect(await screen.findByRole("combobox", { name: /Member and programme cards, this space/ })).toHaveValue("inherit");
});
