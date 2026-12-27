import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { IssueReadiness } from "./IssueReadiness";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest: request }));

const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <IssueReadiness requestId={7} /></QueryClientProvider>);

describe("IssueReadiness", () => {
  beforeEach(() => { request.mockReset(); });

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
});
