import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { expectNoA11yViolations } from "../../test/axe";
import { MemberDetailsPrompt } from "./MemberDetailsPrompt";
import type { MemberDetailsStatus } from "./memberDetailsApi";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), memberRequest }));

const WHY = { id: "why", label: "Why join?", type: "short_text" as const, options: [], required: true };
const incomplete: MemberDetailsStatus = {
  complete: false, blocking: false, missing: [{ id: "why", label: "Why join?", type: "short_text" }],
  application_schema: [WHY], answers: {},
};
const complete: MemberDetailsStatus = { ...incomplete, complete: true, missing: [], answers: { why: "I make things" } };

function show(first: MemberDetailsStatus | Error, props: { makerspaceId?: number; enabled?: boolean } = {}) {
  memberRequest.mockImplementation(async (_path: string, options?: RequestInit) => {
    if (options?.method === "PUT") return complete;
    if (first instanceof Error) throw first;
    return first;
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemberDetailsPrompt makerspaceId={props.makerspaceId ?? 7} enabled={props.enabled} /></QueryClientProvider>);
}

beforeEach(() => { memberRequest.mockReset(); });

describe("MemberDetailsPrompt", () => {
  it("shows nothing when every required detail is already on file", async () => {
    const { container } = show(complete);
    await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/7/details"));
    expect(container).toBeEmptyDOMElement();
  });

  it("shows nothing when the space has the feature off or the server refuses", async () => {
    const { container } = show(new Error("Not found"));
    await waitFor(() => expect(memberRequest).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("does not ask the server while it is disabled (not an active member)", () => {
    const { container } = show(incomplete, { enabled: false });
    expect(memberRequest).not.toHaveBeenCalled();
    expect(container).toBeEmptyDOMElement();
  });

  it("names the missing questions and keeps the form closed until the member chooses to complete", async () => {
    const { container } = show(incomplete);
    expect(await screen.findByText(/Your makerspace needs a few more details/)).toBeVisible();
    expect(screen.getByText(/Still to answer: Why join\?/)).toBeVisible();
    expect(screen.queryByLabelText(/Why join\?/)).toBeNull();
    await expectNoA11yViolations(container);
  });

  it("opens the task, blocks an unanswered required question and saves the answers", async () => {
    show(incomplete);
    fireEvent.click(await screen.findByRole("button", { name: /Complete now/ }));
    const field = await screen.findByLabelText(/Why join\?/);
    fireEvent.click(screen.getByRole("button", { name: "Save my details" }));
    expect(memberRequest.mock.calls.filter(call => call[1]?.method === "PUT")).toHaveLength(0); // blocked client-side
    fireEvent.change(field, { target: { value: "I make things" } });
    fireEvent.click(screen.getByRole("button", { name: "Save my details" }));
    await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/7/details",
      { method: "PUT", body: JSON.stringify({ answers: { why: "I make things" } }) }));
    await waitFor(() => expect(screen.queryByText(/Your makerspace needs a few more details/)).toBeNull());
  });

  it("pre-fills what is already on file", async () => {
    show({ ...incomplete, answers: { why: "kept answer" } });
    fireEvent.click(await screen.findByRole("button", { name: /Complete now/ }));
    expect(await screen.findByDisplayValue("kept answer")).toBeVisible();
  });

  it("opens the task at once when the space holds incomplete members", async () => {
    show({ ...incomplete, blocking: true });
    expect(await screen.findByText(/needs these details before you carry on/)).toBeVisible();
    expect(screen.getByLabelText(/Why join\?/)).toBeVisible();
    expect(screen.queryByRole("button", { name: /Complete now/ })).toBeNull();
  });

  it("keeps the form open and says why when the server refuses the answers", async () => {
    memberRequest.mockImplementation(async (_path: string, options?: RequestInit) => {
      if (options?.method === "PUT") throw new Error("Check your answers.");
      return incomplete;
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
    render(<QueryClientProvider client={client}><MemberDetailsPrompt makerspaceId={7} /></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: /Complete now/ }));
    fireEvent.change(await screen.findByLabelText(/Why join\?/), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Save my details" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Check your answers.");
    expect(screen.getByLabelText(/Why join\?/)).toBeVisible();
  });

  it("keys the query by makerspace so one space never serves another", async () => {
    show(complete, { makerspaceId: 9 });
    await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/9/details"));
  });
});
