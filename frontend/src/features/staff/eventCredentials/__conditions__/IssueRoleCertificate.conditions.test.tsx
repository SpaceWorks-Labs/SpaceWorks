import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { IssueRoleCertificate } from "../IssueRoleCertificate";

// UIEB-EP: issuing a thank-you certificate for one completed contribution. Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const role = (over: object = {}) => ({ id: 81, role: "volunteer", state: "completed", version: 2, ...over }) as never;
function show(r = role()) {
  api.staffRequest.mockImplementation((path: string) => path.includes("eligibility") ? Promise.resolve({ event_version: 7 }) : Promise.resolve({}));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><IssueRoleCertificate eventId={4} role={r} /></QueryClientProvider>);
}
beforeEach(() => { api.staffRequest.mockReset(); });

describe("issue a contribution certificate by role state", () => {
  it("a role that is not completed offers nothing", () => {
    show(role({ state: "approved" }));
    expect(screen.queryByRole("button", { name: "Issue thank-you certificate" })).toBeNull();
  });
  it("a role kind with no certificate (an attendee-style role) offers nothing", () => {
    show(role({ role: "speaker" }));
    expect(screen.queryByRole("button", { name: "Issue thank-you certificate" })).toBeNull();
  });
  it("completed volunteer: confirm sends one subject with the event version and says it is queued", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Issue thank-you certificate" }));
    const confirm = await screen.findByRole("button", { name: "Confirm issue" });
    await waitFor(() => expect(confirm).toBeEnabled());
    fireEvent.click(confirm);
    expect(await screen.findByText(/Certificate issuance queued/)).toBeVisible();
    const call = api.staffRequest.mock.calls.find(item => String(item[0]).endsWith("/certificates/bulk/"))!;
    expect(JSON.parse(call[1].body)).toMatchObject({ expected_version: 7, confirmed_count: 1, publish_event_details: false,
      subjects: [{ subject_kind: "role_assignment", subject_id: 81, kind: "volunteer_thanks" }] });
  });
  it("cannot confirm until eligibility has loaded", () => {
    api.staffRequest.mockReturnValue(new Promise(() => undefined));
    const client = new QueryClient();
    render(<QueryClientProvider client={client}><IssueRoleCertificate eventId={4} role={role()} /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Issue thank-you certificate" }));
    expect(screen.getByRole("button", { name: "Confirm issue" })).toBeDisabled();
  });
  it("a refusal shows the server's sentence inside the dialog and nothing is claimed as queued", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Issue thank-you certificate" }));
    const confirm = await screen.findByRole("button", { name: "Confirm issue" });
    await waitFor(() => expect(confirm).toBeEnabled());
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "This contribution has no verified evidence.", code: "no_evidence" }));
    fireEvent.click(confirm);
    expect(await screen.findByRole("alert")).toHaveTextContent("This contribution has no verified evidence.");
    expect(screen.queryByText(/Certificate issuance queued/)).toBeNull();
  });
  it("sends the bulk issue once while it is in flight", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Issue thank-you certificate" }));
    const confirm = await screen.findByRole("button", { name: "Confirm issue" });
    await waitFor(() => expect(confirm).toBeEnabled());
    let finish: (value: unknown) => void = () => undefined;
    api.staffRequest.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    fireEvent.click(confirm);
    await waitFor(() => expect(confirm).toBeDisabled());
    fireEvent.click(confirm);
    expect(api.staffRequest.mock.calls.filter(item => String(item[0]).endsWith("/certificates/bulk/"))).toHaveLength(1);
    finish({});
  });
});
