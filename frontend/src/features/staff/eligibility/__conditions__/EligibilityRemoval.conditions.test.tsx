import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { EligibilitySettings } from "../EligibilitySettings";
import type { EligibilitySettings as EligibilitySnapshot } from "../eligibilityApi";
import { ItemEligibility } from "../ItemEligibility";

const { request } = vi.hoisted(() => ({ request: vi.fn<(path: string, init?: RequestInit) => Promise<unknown>>() }));
vi.mock("../../../../lib/api", () => ({ staffRequest: request }));

const base = "/admin/makerspaces/7/eligibility";
const data: EligibilitySnapshot = { audiences: [], areas: [{
  area: "booking", item_prefix: "room", legacy_audience: "members", default: { audience: "members" },
  overrides: [{ item_key: "room:4", rule: { audience: "staff" } }],
}] };
const inherited: EligibilitySnapshot = { ...data, areas: data.areas.map(area => ({ ...area, overrides: [] })) };
const writes = () => request.mock.calls.filter(([, init]) => init?.method === "PUT");
const removal = [`${base}/booking`, { method: "PUT", body: JSON.stringify({ item_key: "room:4", rule: null }) }];

beforeEach(() => { request.mockReset(); });

describe.each(["area", "item"])("%s eligibility override removal", (surface) => {
  async function openRemoval(remove: () => Promise<void>) {
    let snapshot = data;
    request.mockImplementation(async (url, init) => {
      if (url === `${base}/booking` && init?.method === "PUT") {
        await remove();
        snapshot = inherited;
        return snapshot;
      }
      if (url === base && !init?.method) return snapshot;
      throw new Error(`Unexpected request ${url}`);
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
    render(<QueryClientProvider client={client}>{surface === "area" ? <EligibilitySettings makerspaceId={7} />
      : <ItemEligibility makerspaceId={7} area="booking" itemKey="room:4" />}</QueryClientProvider>);
    if (surface === "item") {
      const audience = await screen.findByRole("combobox", { name: "Who can use this" });
      expect(audience).toHaveValue("staff");
      fireEvent.change(audience, { target: { value: "" } });
    }
    const action = surface === "area" ? "Remove the override for room:4" : "Use the space default";
    fireEvent.click(await screen.findByRole("button", { name: action }));
    return { client, action, dialog: screen.getByRole("dialog", { name: "Remove eligibility override?" }) };
  }

  async function expectRefreshed(client: QueryClient) {
    await waitFor(() => expect(client.getQueryData(["eligibility", 7])).toEqual(inherited));
  }

  it("names the override and inherited rule and sends one removal while pending", async () => {
    let finish!: () => void;
    const pending = new Promise<void>(resolve => { finish = resolve; });
    const { client, dialog } = await openRemoval(() => pending);
    expect(dialog).toHaveAccessibleDescription("This removes any eligibility override for room:4. The item will use the space default. This cannot be undone.");
    expect(writes()).toEqual([]);

    const confirm = within(dialog).getByRole("button", { name: "Remove override" });
    act(() => { fireEvent.click(confirm); fireEvent.click(confirm); });
    await waitFor(() => expect(confirm).toBeDisabled());
    expect(within(dialog).getByRole("button", { name: "Cancel" })).toBeDisabled();
    fireEvent.click(confirm);
    expect(writes()).toEqual([removal]);

    await act(async () => { finish(); });
    await expectRefreshed(client);
    expect(writes()).toEqual([removal]);
  });

  it("cancels the eligibility removal without sending a write", async () => {
    const { action, dialog } = await openRemoval(async () => {});
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Remove eligibility override?" })).toBeNull());
    expect(screen.getByRole("button", { name: action })).toBeEnabled();
    expect(writes()).toEqual([]);
  });

  it.each([
    { status: 400, code: "eligibility_invalid", body: { item_key: ["This area has no such item."] }, copy: "This area has no such item." },
    { status: 403, code: "permission_denied", body: { detail: "You do not have permission to perform this action." }, copy: "You do not have permission to perform this action." },
    { status: 404, code: "not_found", body: { detail: "Not found." }, copy: "This item doesn't exist or you can't access it." },
  ])("shows eligibility removal refusal $status $code without Retry", async ({ status, code, body, copy }) => {
    const { client, dialog } = await openRemoval(async () => { throw new StructuredApiError(status, { ...body, code }); });
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove override" }));
    expect(await screen.findByText(copy)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
    expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
    expect(writes()).toEqual([removal]);
  });

  it("retries an outage for the same confirmed eligibility override", async () => {
    const remove = vi.fn<() => Promise<void>>().mockRejectedValueOnce(new StructuredApiError(503, {
      code: "service_unavailable", detail: "Eligibility settings are temporarily unavailable.",
    })).mockResolvedValue(undefined);
    const { client, dialog } = await openRemoval(remove);
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove override" }));
    expect(await screen.findByText("Eligibility settings are temporarily unavailable.")).toBeVisible();
    expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await expectRefreshed(client);
    expect(writes()).toEqual([removal, removal]);
  });
});
