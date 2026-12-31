import { onlineManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { IssueReadiness } from "./IssueReadiness";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest: request }));

const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <IssueReadiness requestId={7} /></QueryClientProvider>);

describe("IssueReadiness", () => {
  beforeEach(() => { request.mockReset(); });
  afterEach(() => { onlineManager.setOnline(true); });

  it("asks for the one opened request and says why it cannot be handed out", async () => {
    request.mockResolvedValue({ issue_blocked_reason: "term_lapsed" });
    mount();
    expect(await screen.findByRole("alert")).toHaveTextContent(/membership term has ended/);
    expect(request).toHaveBeenCalledWith("/admin/requests/7/issue");
  });

  it("says when the check itself failed", async () => {
    request.mockImplementation(async () => { throw new Error("offline"); });
    mount();
    expect(await screen.findByRole("alert")).toHaveTextContent(/Couldn't check/);
  });

  it("shows the checking state on reopening until the fresh answer is there", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(["issue-readiness", 7], { issue_blocked_reason: "" });
    let answer = (_: { issue_blocked_reason: string }) => {};
    request.mockImplementation(() => new Promise(resolve => { answer = resolve; }));
    render(<QueryClientProvider client={client}><IssueReadiness requestId={7} /></QueryClientProvider>);
    expect(screen.getByText(/Checking whether this can be handed out/)).toBeInTheDocument();
    answer({ issue_blocked_reason: "term_lapsed" });
    expect(await screen.findByRole("alert")).toHaveTextContent(/membership term has ended/);
  });

  it.each([true, false])("keeps the checking state while there is no connection (cached answer: %s)", (cached) => {
    onlineManager.setOnline(false);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    if (cached) client.setQueryData(["issue-readiness", 7], { issue_blocked_reason: "" });
    render(<QueryClientProvider client={client}><IssueReadiness requestId={7} /></QueryClientProvider>);
    expect(screen.getByText(/Checking whether this can be handed out/)).toBeInTheDocument();
    expect(request).not.toHaveBeenCalled();
  });
});
