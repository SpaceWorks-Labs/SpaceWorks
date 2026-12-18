import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "../../lib/api";
import { EraserProviderCard } from "./EraserProviderCard";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: vi.fn() }));

it("drops a successful test when opening the replacement form", async () => {
  const result = { configured: true, provider_url: "https://example.test", fingerprint: "hash",
    last_test_at: null, last_test_ok: null, last_test_error: "", use_platform_provider: false, platform_available: false, effective: "space" };
  vi.mocked(staffRequest).mockImplementation(async (path) => path.endsWith("/test") ? { ok: true } : result);
  render(<QueryClientProvider client={new QueryClient()}><EraserProviderCard scope={{ kind: "space", makerspaceId: 7 }} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Test connection" }));
  expect(await screen.findByText("The service answered correctly.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Replace service" }));
  expect(screen.queryByText("The service answered correctly.")).toBeNull();
});
