import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { PosMemberPicker } from "./PosMemberPicker";

vi.mock("./staffShopOrdersApi", () => ({ findMembers: () => Promise.reject(new Error("down")) }));

it("does not claim 'No member matches' when the search itself failed", async () => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <PosMemberPicker makerspaceId={1} member={null} onChange={() => undefined} /></QueryClientProvider>);
  fireEvent.change(screen.getByPlaceholderText("Name or username"), { target: { value: "asha" } });
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(screen.queryByText("No member matches.")).not.toBeInTheDocument();
});
