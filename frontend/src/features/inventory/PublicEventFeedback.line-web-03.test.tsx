import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api";
import { TenantProvider } from "../../lib/tenant";
import { PublicEventFeedbackPage } from "./PublicEventFeedbackPage";

const { feedback } = vi.hoisted(() => ({ feedback: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), tenantPublicRequest: feedback }));
vi.mock("./usePublicInventory", () => ({ useTenantBootstrap: () => ({}) }));

it("keeps a successful response when the survey can no longer be fetched", async () => {
  let submitted = false;
  feedback.mockImplementation((_slug, _path, init) => {
    if (init?.method === "POST") {
      submitted = true;
      return Promise.resolve({ thank_you_text: "Saved feedback.", certificate: null });
    }
    if (submitted) return Promise.reject(new StructuredApiError(429, { code: "throttled" }));
    return Promise.resolve({ event: { title: "Workshop" }, survey: { title: "Survey", questions: [] }, mode: "anonymous", requires_auth: false });
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><TenantProvider><MemoryRouter initialEntries={["/m/lab/events/event-1/feedback"]}>
    <Routes><Route path="/m/:slug/events/:publicToken/feedback" element={<PublicEventFeedbackPage />} /></Routes>
  </MemoryRouter></TenantProvider></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Submit feedback" }));
  expect(await screen.findByText("Saved feedback.")).toBeVisible();
  expect(feedback).toHaveBeenCalledTimes(2);
  expect(screen.queryByText("Feedback unavailable")).toBeNull();
});
