import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PagePager } from "../../components/ui";
import { memberRequest } from "../../lib/api";
import { usePaymentHistory } from "./usePaymentHistory";

vi.mock("../../lib/api", async original => ({
  ...(await original<typeof import("../../lib/api")>()), memberRequest: vi.fn(),
}));

function History() {
  const query = usePaymentHistory(7, ["member", "payments"], true);
  return <>{query.data?.results.map(payment => <p key={payment.id}>{payment.subject_label}</p>)}<PagePager {...query.pager} /></>;
}

it("requests and displays a bounded second page of member charges", async () => {
  const request = vi.mocked(memberRequest);
  request.mockResolvedValueOnce({ count: 25, next: "?page=2", previous: null, results: [{ id: 1, subject_label: "First charge" }] })
    .mockResolvedValueOnce({ count: 25, next: null, previous: "?page=1", results: [{ id: 25, subject_label: "Last charge" }] });
  render(<QueryClientProvider client={new QueryClient()}><History /></QueryClientProvider>);
  expect(await screen.findByText("First charge")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: /next/i }));
  expect(await screen.findByText("Last charge")).toBeVisible();
  expect(screen.queryByText("First charge")).toBeNull();
  expect(request.mock.calls.map(([path]) => path)).toEqual([
    "/member/makerspaces/7/payments?page=1", "/member/makerspaces/7/payments?page=2",
  ]);
});
