import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { PublicRequestPanel } from "./PublicRequestPanel";
import { isUsable } from "../../test/controls";

const { memberRequest, bootstrapTenant, submitPublicRequest } = vi.hoisted(() => ({
  memberRequest: vi.fn(), bootstrapTenant: vi.fn(), submitPublicRequest: vi.fn(),
}));
vi.mock("../../lib/api", async original => ({
  ...await original<typeof import("../../lib/api")>(), memberRequest, bootstrapTenant,
}));
vi.mock("../../lib/api/sessionTokens", async original => ({
  ...await original<typeof import("../../lib/api/sessionTokens")>(), hasSessionIdentity: () => true, getSessionOwner: () => "1",
}));
vi.mock("./useIntakeScope", () => ({ useIntakeScope: () => ({ context: "person", owner: "1" }) }));
vi.mock("./useRestoreMemberSession", () => ({ useRestoreMemberSession: () => {} }));
vi.mock("./api", () => ({ submitPublicRequest, requestContactCode: vi.fn() }));
vi.mock("../payments/PricePreview", () => ({ PricePreview: () => null }));
vi.mock("../presence/location", async original => ({
  ...await original<typeof import("../presence/location")>(),
  locationPermission: async () => "granted",
  readLocation: async () => ({ ok: true, reading: { latitude: 10, longitude: 76, accuracy: 5 } }),
}));

beforeEach(() => {
  memberRequest.mockReset();
  bootstrapTenant.mockReset().mockResolvedValue({ makerspace: { geofence_enabled: true } });
  submitPublicRequest.mockReset().mockResolvedValue({ status: "pending_approval" });
});

function mount(slug: string, initiallyActive: boolean) {
  const session = { active: true, status: "visiting", expires_at: "2099-01-01T00:00:00Z" };
  memberRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path === "/auth/me") return { id: 1 };
    if (path.endsWith("/current")) return {
      active: initiallyActive, session: initiallyActive ? session : null,
      personal_opt_out_allowed: false, presets: [60, 120],
    };
    if (path.endsWith("/projects")) return { results: [] };
    if (path.endsWith("/presence-sessions") && init?.method === "POST") return session;
    throw new Error(`Unexpected member request ${path}`);
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <PublicRequestPanel items={[{ productId: 7, name: "Logic analyzer", quantity: 1 }]}
      makerspaceSlug={slug} modules={["membership", "presence"]} features={[]} contextual={false} onClear={vi.fn()} />
  </QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Request purpose"), { target: { value: "Robot build" } });
}

const submitButton = () => screen.getByRole("button", { name: "Submit request" });

async function checkIn(slug: string) {
  fireEvent.click(await screen.findByRole("button", { name: "Check in to borrow" }));
  const dialog = await screen.findByRole("dialog", { name: "Check in" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Check in" }));
  await waitFor(() => expect(submitButton()).not.toHaveAttribute("aria-disabled"));
  expect(memberRequest).toHaveBeenCalledWith(`/public/${slug}/presence-sessions`, {
    method: "POST", body: JSON.stringify({ duration_minutes: 120, latitude: 10, longitude: 76, accuracy: 5, status: "visiting" }),
  });
}

it("offers check-in before sending when presence is known to be inactive", async () => {
  mount("before-presence", false);
  expect(await screen.findByRole("button", { name: "Check in to borrow" })).toBeEnabled();
  expect(submitButton()).toHaveAttribute("aria-disabled", "true");
  expect(submitPublicRequest).not.toHaveBeenCalled();

  await checkIn("before-presence");
  fireEvent.click(submitButton());
  expect(await screen.findByText("Request submitted")).toBeVisible();
  expect(submitPublicRequest).toHaveBeenCalledTimes(1);
});

it("lets the member check in and resubmit after a typed presence refusal", async () => {
  submitPublicRequest.mockRejectedValueOnce(new StructuredApiError(403, {
    code: "presence_required", detail: "An active presence session is required.",
  }));
  mount("after-presence", true);
  await waitFor(() => expect(isUsable(submitButton())).toBe(true));
  fireEvent.click(submitButton());
  expect(await screen.findByRole("button", { name: "Check in to borrow" })).toBeEnabled();
  expect(submitButton()).toHaveAttribute("aria-disabled", "true");
  expect(screen.queryByText(/previous request may have been submitted/i)).toBeNull();

  await checkIn("after-presence");
  fireEvent.click(submitButton());
  expect(await screen.findByText("Request submitted")).toBeVisible();
  expect(submitPublicRequest).toHaveBeenCalledTimes(2);
});
