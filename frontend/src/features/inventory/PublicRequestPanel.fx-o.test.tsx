import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { PublicRequestPanel } from "./PublicRequestPanel";

vi.mock("./useIntakeScope", () => ({ useIntakeScope: () => ({ context: "person", owner: "1" }) }));
vi.mock("../../lib/api/sessionTokens", () => ({ hasSessionIdentity: () => true, getSessionOwner: () => "1" }));
vi.mock("../../lib/api", async importOriginal => ({
  ...await importOriginal<typeof import("../../lib/api")>(), memberRequest: vi.fn(),
}));
vi.mock("../payments/PricePreview", () => ({ PricePreview: () => null }));
import { memberRequest } from "../../lib/api";

it.each(["restricted", "suspended"] as const)("explains a %s account on the borrow panel", async status => {
  vi.mocked(memberRequest).mockRejectedValue(new StructuredApiError(401, { code: "account_" + status }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}>
    <PublicRequestPanel items={[{ productId: 4, name: "Drill", quantity: 1 }]} makerspaceSlug="lab"
      modules={["request_workflow"]} features={[]} onClear={vi.fn()} />
  </QueryClientProvider>);
  expect(await screen.findByText(new RegExp("Your account is " + status))).toBeVisible();
  expect(screen.getByRole("button", { name: "Submit request" })).toHaveAttribute("aria-disabled", "true");
  expect(screen.getByRole("link", { name: "Payments & receipts" })).toHaveAttribute("href", "/m/lab/member/payments");
  expect(screen.queryByRole("link", { name: "Sign in to borrow" })).toBeNull();
});
