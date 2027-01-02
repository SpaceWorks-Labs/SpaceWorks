import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { ReportProblem } from "./ReportProblem";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), memberRequest: request }));

it("requires the loan item before enabling report submission and provides retry for its read", async () => {
  let fail!: (error: Error) => void;
  request.mockImplementationOnce(() => new Promise((_resolve, reject) => { fail = reject; }));
  request.mockResolvedValueOnce([{ product_id: 2, asset_id: null, name: "Drill" }]);
  request.mockResolvedValueOnce({ id: 10, state: "reported" });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ReportProblem source={{ makerspace_id: 4, loan_id: 8 }} />
  </QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Report a problem" }));
  fireEvent.change(screen.getByLabelText("What's wrong"), { target: { value: "Worn switch" } });
  fireEvent.change(screen.getByLabelText("Details (optional)"), { target: { value: "Intermittent contact" } });
  const send = screen.getByRole("button", { name: "Send report" });
  expect(send).toBeDisabled();
  await waitFor(() => expect(request).toHaveBeenCalledTimes(1));
  fail(new StructuredApiError(503, { code: "unavailable", detail: "Loan items are temporarily unavailable." }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Loan items are temporarily unavailable.");
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(send).toBeEnabled());
  fireEvent.click(send);
  expect(await screen.findByText(/the space has your report/i)).toBeInTheDocument();
  expect(request).toHaveBeenLastCalledWith("/member/issues", expect.objectContaining({
    headers: { "Idempotency-Key": expect.any(String) },
    body: expect.stringContaining('"product_id":2'),
  }));
});
