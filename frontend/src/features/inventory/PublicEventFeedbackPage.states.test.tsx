import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { TenantProvider } from "../../lib/tenant";
import { PublicEventFeedbackPage } from "./PublicEventFeedbackPage";

Object.defineProperty(window, "matchMedia", { configurable: true, value: (query: string) => ({ matches: true, media: query,
  addEventListener: () => undefined, removeEventListener: () => undefined }) });

const { tenantPublicRequest, refreshAccessToken, getAccessToken } = vi.hoisted(() => ({ tenantPublicRequest: vi.fn(), refreshAccessToken: vi.fn(), getAccessToken: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), tenantPublicRequest, refreshAccessToken, getAccessToken,
  bootstrapTenant: async () => ({ makerspace: { id: 1, name: "Lab" }, branding: {}, theme: {}, modules: [], features: [] }) }));

const question = { id: "q1", label: "What did you learn?", type: "short_text", options: [], required: true };
const form = (patch: object = {}) => ({ event: { title: "Wood workshop", starts_at: "2026-11-01T10:00:00Z", ends_at: "2026-11-01T12:00:00Z" },
  survey: { title: "How was it?", thank_you_text: "Thanks for coming", questions: [question] }, mode: "anonymous", requires_auth: false, certificate: null, ...patch });

function show() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={["/m/lab/events/tok/feedback"]}>
    <TenantProvider><Routes><Route path="/m/:slug/events/:publicToken/feedback" element={<PublicEventFeedbackPage />} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
}
const serve = (data: object, post?: () => unknown) => tenantPublicRequest.mockImplementation(async (_slug: string, _path: string, init?: RequestInit) => {
  if (init?.method === "POST") return post ? post() : { thank_you_text: "Thanks for coming", certificate: null };
  return data;
});
beforeEach(() => { tenantPublicRequest.mockReset(); refreshAccessToken.mockReset().mockResolvedValue(false); getAccessToken.mockReset().mockReturnValue(null); });

describe("event feedback survey", () => {
  it("open anonymous survey: required answer blocks the send, then a send shows the thank-you", async () => {
    serve(form());
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Submit feedback" }));
    expect(tenantPublicRequest).not.toHaveBeenCalledWith("lab", expect.any(String), expect.objectContaining({ method: "POST" }));
    fireEvent.change(screen.getByLabelText(/What did you learn/), { target: { value: "Carving" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit feedback" }));
    expect(await screen.findByText("Thanks for coming")).toBeInTheDocument();
    const post = tenantPublicRequest.mock.calls.find(([, , init]) => init?.method === "POST")!;
    expect(JSON.parse(post[2].body)).toEqual({ answers: { q1: "Carving" } });
  });

  it("closed, not ended or bad link (400): says feedback is unavailable", async () => {
    tenantPublicRequest.mockRejectedValue(new StructuredApiError(400, { detail: "closed" }));
    show();
    expect(await screen.findByText("Feedback unavailable")).toBeInTheDocument();
    expect(screen.getByText(/survey is closed/)).toBeInTheDocument();
  });

  it("sign-in survey for a signed-out visitor: offers member sign in and keeps Submit disabled", async () => {
    serve(form({ mode: "identified", requires_auth: true }));
    show();
    expect(await screen.findByText("Sign in to share your feedback.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Submit feedback" })).toBeDisabled();
  });

  it("certificate survey: also sends the registration email", async () => {
    getAccessToken.mockReturnValue("token");
    serve(form({ mode: "certificate", requires_auth: true }));
    show();
    fireEvent.change(await screen.findByLabelText(/What did you learn/), { target: { value: "Carving" } });
    fireEvent.change(screen.getByLabelText("Registration email"), { target: { value: "asha@example.test" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit feedback" }));
    await waitFor(() => expect(tenantPublicRequest.mock.calls.some(([, , init]) => init?.method === "POST")).toBe(true));
    const post = tenantPublicRequest.mock.calls.find(([, , init]) => init?.method === "POST")!;
    expect(JSON.parse(post[2].body)).toEqual({ answers: { q1: "Carving" }, email: "asha@example.test" });
  });

  it("a refused send keeps the answers and shows the reason", async () => {
    serve(form(), () => { throw new StructuredApiError(409, { detail: "raw server text", code: "feedback_conflict" }); });
    show();
    fireEvent.change(await screen.findByLabelText(/What did you learn/), { target: { value: "Carving" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit feedback" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Feedback was already sent for this registration with different answers.");
    expect(screen.getByRole("alert")).not.toHaveTextContent("raw server text");
    expect(screen.getByLabelText(/What did you learn/)).toHaveValue("Carving");
  });

  it("persona-fx-public: a failure the page has no words for never shows the raw request text", async () => {
    serve(form(), () => { throw new Error("TypeError: Failed to fetch at line 3"); });
    show();
    fireEvent.change(await screen.findByLabelText(/What did you learn/), { target: { value: "Carving" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit feedback" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't send your feedback. Try again.");
    expect(screen.getByRole("alert")).not.toHaveTextContent("Failed to fetch");
  });

  it("persona-fx-public F3: a certificate response points at the event history, where an account-only guest can reach it", async () => {
    serve(form({ mode: "certificate", requires_auth: false }), () => ({ thank_you_text: "", certificate: { status: "queued" } }));
    show();
    fireEvent.change(await screen.findByLabelText(/What did you learn/), { target: { value: "Carving" } });
    fireEvent.change(screen.getByLabelText("Registration email"), { target: { value: "asha@example.test" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit feedback" }));
    expect(await screen.findByText("Your certificate is being prepared. Download it from your event history.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open your event history" })).toHaveAttribute("href", expect.stringMatching(/member\/events\/history$/));
  });
});

// screens-08-r2 F1: an outage of the session check is not "signed out".
it("offers another try, not a sign-in, when the session could not be checked", async () => {
  refreshAccessToken.mockRejectedValue(new TypeError("Failed to fetch"));
  serve(form({ mode: "identified", requires_auth: true }));
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
  expect(await screen.findByText(/couldn't check your sign-in/)).toBeVisible();
  expect(screen.queryByRole("link", { name: "Member sign in" })).toBeNull();
});
