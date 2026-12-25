import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { TenantProvider } from "../../lib/tenant";
import { HelpPage } from "./HelpPage";

afterEach(() => vi.unstubAllGlobals());

// screens-08-r2 F1. In its own file: the guide asks only while no session of this page load was cleared.
it("offers another try and no sign-in while the session cannot be checked, then the sign-in after a refusal", async () => {
  let refresh = () => new Response("{}", { status: 503 });
  vi.stubGlobal("fetch", vi.fn(async () => refresh()));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <TenantProvider><MemoryRouter initialEntries={["/help"]}><Routes><Route path="/help" element={<HelpPage />} /></Routes></MemoryRouter></TenantProvider>
  </QueryClientProvider>);
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(screen.getByText(/couldn't check your sign-in/)).toBeVisible();
  expect(screen.queryAllByRole("link", { name: /^sign in$/i })).toHaveLength(0);
  refresh = () => new Response(JSON.stringify({ detail: "No refresh cookie.", code: "token_not_valid" }), { status: 401 });
  fireEvent.click(retry);
  expect((await screen.findAllByRole("link", { name: /^sign in$/i })).length).toBeGreaterThan(0);
});
