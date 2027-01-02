import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { PublicRequestPanel } from "./PublicRequestPanel";
import { isUsable } from "../../test/controls";

const { memberRequest, submitPublicRequest } = vi.hoisted(() => ({
  memberRequest: vi.fn().mockResolvedValue({ id: 1 }), submitPublicRequest: vi.fn(),
}));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), memberRequest }));
vi.mock("../../lib/api/sessionTokens", async original => ({
  ...await original<typeof import("../../lib/api/sessionTokens")>(), hasSessionIdentity: () => true, getSessionOwner: () => "1",
}));
vi.mock("./useIntakeScope", () => ({ useIntakeScope: () => ({ context: "person", owner: "1" }) }));
vi.mock("./useRestoreMemberSession", () => ({ useRestoreMemberSession: () => {} }));
vi.mock("./api", () => ({ submitPublicRequest, requestContactCode: vi.fn() }));
vi.mock("../payments/PricePreview", () => ({ PricePreview: () => null }));

it("keeps the key when retrying the same signed-in request", async () => {
  submitPublicRequest.mockRejectedValueOnce(new StructuredApiError(400, {
    code: "validation_error", detail: "Try this request again.",
  })).mockResolvedValue({ status: "pending_approval" });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>
    <PublicRequestPanel items={[{ productId: 7, name: "Drill", quantity: 1 }]} makerspaceSlug="fx-q-borrow"
      modules={["request_workflow"]} features={[]} contextual={false} onClear={vi.fn()} />
  </QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Request purpose"), { target: { value: "Repair" } });
  const submit = () => screen.getByRole("button", { name: "Submit request" });
  await waitFor(() => expect(isUsable(submit())).toBe(true));
  fireEvent.click(submit());
  await screen.findByText("Try this request again.");
  fireEvent.click(submit());
  await screen.findByText("Request submitted");
  expect(submitPublicRequest.mock.calls[0][2]).toMatch(/^[a-f\d-]{36}$/i);
  expect(submitPublicRequest.mock.calls[1]).toEqual(submitPublicRequest.mock.calls[0]);
});
