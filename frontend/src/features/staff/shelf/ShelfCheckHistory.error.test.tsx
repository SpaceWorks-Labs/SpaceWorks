import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { ShelfCheckHistory } from "./ShelfCheckHistory";

vi.mock("./shelfApi", async () => ({
  ...await vi.importActual<object>("./shelfApi"),
  shelfApi: { checks: () => Promise.reject(new Error("boom")) },
}));

it("shows an error, not the empty message, when the history fails to load", async () => {
  render(<QueryClientProvider client={new QueryClient()}><ShelfCheckHistory makerspaceId={1} /></QueryClientProvider>);
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(screen.queryByText("No shelf checks saved yet.")).not.toBeInTheDocument();
});
