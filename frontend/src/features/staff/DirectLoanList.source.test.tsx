/** persona-fx-lending-r3 F3 (decision 2177): a self-checkout loan opened by `?loan=` is returned by staff from its row. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

vi.mock("../../lib/api", async importOriginal => ({ ...await importOriginal<typeof import("../../lib/api")>(),
  staffRequest: vi.fn().mockRejectedValue(new Error("not used")) }));

import { DirectLoanList, type DirectLoan } from "./DirectLoanList";

const loan = (source: string): DirectLoan => ({ id: 5, source, public_token: "tok", status: "checked_out",
  target_label: "Drill", due_at: null, issued_by: null, items: [{ product_name: "Drill", quantity: 1 }] });

it("labels a self-checkout loan and offers its Return; a direct handout carries no source label", () => {
  const onReturn = vi.fn();
  const { unmount } = render(<QueryClientProvider client={new QueryClient()}>
    <DirectLoanList loans={[loan("public_self_checkout")]} onReturn={onReturn} /></QueryClientProvider>);
  expect(screen.getByText("Self-checkout")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Return" }));
  expect(onReturn).toHaveBeenCalledWith(expect.objectContaining({ id: 5, source: "public_self_checkout" }));
  unmount();
  render(<QueryClientProvider client={new QueryClient()}>
    <DirectLoanList loans={[loan("admin_direct")]} onReturn={vi.fn()} /></QueryClientProvider>);
  expect(screen.queryByText("Self-checkout")).toBeNull();
});
