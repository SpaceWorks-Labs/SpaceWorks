/** line-web-04a P3-F8: a disabled "Send report" says what is missing; r2 F6: the reason is reachable by keyboard. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ReportProblem } from "./ReportProblem";

const api = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), ...api }));

it("describes the disabled Send button with the missing field", async () => {
  api.memberRequest.mockResolvedValue([{ product_id: 1, asset_id: null, name: "Drill" }, { product_id: 2, asset_id: 5, name: "Scope" }]);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ReportProblem source={{ makerspace_id: 4, loan_id: 8 }} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Report a problem" }));
  await screen.findByLabelText("Which item");
  const send = screen.getByRole("button", { name: "Send report" });
  expect(send).toHaveAttribute("aria-disabled", "true");
  send.focus();
  expect(send).toHaveFocus();
  expect(send).toHaveAccessibleDescription("Say what's wrong to send the report.");
  const before = api.memberRequest.mock.calls.length;
  fireEvent.click(send);
  fireEvent.submit(send.closest("form")!);
  expect(api.memberRequest.mock.calls.length).toBe(before);
  fireEvent.change(screen.getByLabelText("What's wrong"), { target: { value: "No display" } });
  expect(send).toHaveAccessibleDescription("Choose which item has the problem.");
  fireEvent.change(screen.getByLabelText("Which item"), { target: { value: "2:5" } });
  expect(send).not.toHaveAttribute("aria-disabled");
  expect(send).not.toHaveAttribute("aria-describedby");
});
