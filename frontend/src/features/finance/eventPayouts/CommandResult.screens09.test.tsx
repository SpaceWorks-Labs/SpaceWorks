import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { memberRequest, staffRequest } from "../../../lib/api";
import { MemberPayoutDetail } from "./MemberPayoutDetail";
import { PayoutDetail } from "./PayoutDetail";
import { payeeContext, payout, scope } from "./testData";

// Screens-09 F7: every command raises the version, which remounts the forms; the result has to outlive that.
vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), memberRequest: vi.fn(), staffRequest: vi.fn() }));
let version: number;
const answer = async (path: string, options?: RequestInit) => {
  if (options?.method) { version += 1; return { id: payout.id, version, state: "open" }; }
  return path.includes("/payee/") ? payeeContext : { ...payout, version };
};
beforeEach(() => { version = 3; vi.mocked(memberRequest).mockReset().mockImplementation(answer as never); vi.mocked(staffRequest).mockReset().mockImplementation(answer as never); });
const mount = (ui: ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

it("keeps the result of a finance command on screen and focused after the new version loads", async () => {
  mount(<PayoutDetail scope={scope} id="obligation" />);
  const form = await screen.findByRole("form", { name: "Place finance hold" });
  fireEvent.change(within(form).getByLabelText("Hold reason code"), { target: { value: "evidence_reviewed" } });
  fireEvent.click(within(form).getByRole("checkbox"));
  fireEvent.click(within(form).getByRole("button", { name: "Place hold" }));
  const result = await screen.findByText("The hold change was recorded.");
  await waitFor(() => expect(result).toHaveFocus());
  // The form itself did remount: its confirmation is empty again, and the result is still there.
  expect(within(screen.getByRole("form", { name: "Place finance hold" })).getByRole("checkbox")).not.toBeChecked();
  expect(result).toBeVisible();
  expect(result).toBeInTheDocument();
});

it("tells a member that their routing details were saved", async () => {
  mount(<MemberPayoutDetail actorId={73} id="obligation" />);
  fireEvent.change(await screen.findByLabelText("Country and payment method"), { target: { value: "IN:upi:in_upi:1" } });
  fireEvent.change(screen.getByLabelText("Account holder name"), { target: { value: "Asha" } });
  fireEvent.change(screen.getByLabelText("UPI ID"), { target: { value: "asha@bank" } });
  fireEvent.click(screen.getByLabelText("I checked these details and agree to their use for this reimbursement."));
  fireEvent.click(screen.getByRole("button", { name: "Submit payment routing" }));
  const result = await screen.findByText("Routing change recorded. The updated view shows only masked values.");
  await waitFor(() => expect(result).toHaveFocus());
  await waitFor(() => expect(screen.getByLabelText("Country and payment method")).toHaveValue(""));
  expect(result).toBeVisible();
});
