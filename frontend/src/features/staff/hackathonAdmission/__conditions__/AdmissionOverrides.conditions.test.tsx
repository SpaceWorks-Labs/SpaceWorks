import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { DecisionBatchPanel } from "../DecisionBatchPanel";
import { RsvpOverridePanel } from "../RsvpOverridePanel";
import { EventTimeZone } from "../../../events/EventTimeInput";

// UIEB-EP: staff hackathon admission edits (RSVP on behalf, private decision batches). Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

function client() {
  const c = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return { c, invalidate: vi.spyOn(c, "invalidateQueries") };
}
const never = () => { let finish: (value: unknown) => void = () => undefined; const promise = new Promise(resolve => { finish = resolve; }); return { promise, finish }; };
beforeEach(() => { api.staffRequest.mockReset(); });

function rsvp() {
  const { c, invalidate } = client();
  render(<QueryClientProvider client={c}><EventTimeZone.Provider value="Asia/Kolkata"><RsvpOverridePanel eventId={4} applicationId={9} version={2} name="Applicant 7F" /></EventTimeZone.Provider></QueryClientProvider>);
  return invalidate;
}

const record = () => {
  fireEvent.click(screen.getByRole("button", { name: "Record RSVP on behalf" }));
  fireEvent.click(screen.getByRole("button", { name: "Record reply" }));
};

describe("RSVP assistance", () => {
  it("says whom it helps, and records a reply after an extension with the newer version (screens-03 F24)", async () => {
    api.staffRequest.mockResolvedValue({ id: 9, version: 3 });
    rsvp();
    expect(screen.getByRole("heading", { name: "RSVP help for Applicant 7F" })).toBeVisible();
    fireEvent.change(screen.getByLabelText("New deadline"), { target: { value: "2026-12-20T10:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Extend RSVP deadline" }));
    expect(await screen.findByText("New deadline recorded for Applicant 7F.")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Participant decision"), { target: { value: "decline" } });
    fireEvent.click(screen.getByRole("button", { name: "Record RSVP on behalf" }));
    expect(api.staffRequest).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/Applicant 7F gives up the offered place/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Record reply" }));
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledTimes(2));
    expect(JSON.parse(api.staffRequest.mock.calls[1][1].body)).toMatchObject({ expected_version: 3, decision: "decline" });
  });
  it("extending needs a deadline first, then posts the reason and reloads the admission list", async () => {
    api.staffRequest.mockResolvedValue({});
    const invalidate = rsvp();
    expect(screen.getByRole("button", { name: "Extend RSVP deadline" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("New deadline"), { target: { value: "2026-12-20T10:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Extend RSVP deadline" }));
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/admin/events/4/applications/9/extend-rsvp/", expect.anything()));
    const body = JSON.parse(api.staffRequest.mock.calls[0][1].body);
    expect(body).toMatchObject({ expected_version: 2, reason_code: "participant_requested", rsvp_due_at: "2026-12-20T04:30:00.000Z" });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["staff-event-admission", 4] }));
  });
  it("records the participant's decision on their behalf with the chosen reason", async () => {
    api.staffRequest.mockResolvedValue({});
    rsvp();
    fireEvent.change(screen.getByLabelText("Participant decision"), { target: { value: "waitlist" } });
    record();
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/admin/events/4/applications/9/rsvp-on-behalf/", expect.anything()));
    expect(JSON.parse(api.staffRequest.mock.calls[0][1].body)).toMatchObject({ decision: "waitlist", expected_version: 2 });
  });
  it("a stale version reads as plain copy, never the raw code", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "raw", code: "stale_version" }));
    rsvp();
    record();
    expect(await screen.findByText("This changed since you opened it. Refresh and try again.")).toBeVisible();
  });
  it("sends one command while the first is in flight", async () => {
    const wait = never();
    api.staffRequest.mockReturnValue(wait.promise);
    rsvp();
    record();
    await waitFor(() => expect(screen.getByRole("button", { name: "Record RSVP on behalf" })).toBeDisabled());
    expect(api.staffRequest).toHaveBeenCalledTimes(1);
    wait.finish({});
  });
});

const selections = [{ subject_type: "application", subject_id: 1, outcome: "offer" }] as never;
function batch(extra: Partial<Parameters<typeof DecisionBatchPanel>[0]> = {}) {
  const { c, invalidate } = client();
  const onReleased = vi.fn();
  render(<QueryClientProvider client={c}><DecisionBatchPanel eventId={4} selections={selections} onReleased={onReleased} {...extra} /></QueryClientProvider>);
  return { invalidate, onReleased };
}
const draft = { id: 21, version: 1, state: "draft", decisions: [{}, {}] };

describe("private decision batch", () => {
  it("nothing selected: staging and preview are disabled", () => {
    batch({ selections: [] });
    expect(screen.getByRole("button", { name: "Preview capacity" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Stage private decisions" })).toBeDisabled();
  });
  it("staging a draft shows its release controls, releasing reloads the admission list and calls back", async () => {
    api.staffRequest.mockResolvedValueOnce(draft).mockResolvedValueOnce({ ...draft, state: "released" });
    const { invalidate, onReleased } = batch();
    fireEvent.click(screen.getByRole("button", { name: "Stage private decisions" }));
    expect(await screen.findByText("Private draft")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Release this batch" }));
    fireEvent.click(await screen.findByRole("button", { name: "Release decisions" }));
    await waitFor(() => expect(onReleased).toHaveBeenCalledTimes(1));
    expect(JSON.parse(api.staffRequest.mock.calls[1][1].body)).toMatchObject({ batch_id: 21, expected_version: 1 });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["staff-event-admission", 4] });
  });
  it("a refused release shows plain copy and keeps the draft so it can be refreshed or cancelled", async () => {
    api.staffRequest.mockResolvedValueOnce(draft).mockRejectedValueOnce(new StructuredApiError(409, { detail: "raw", code: "plan_changed" }));
    const { onReleased } = batch();
    fireEvent.click(screen.getByRole("button", { name: "Stage private decisions" }));
    fireEvent.click(await screen.findByRole("button", { name: "Release this batch" }));
    fireEvent.click(await screen.findByRole("button", { name: "Release decisions" }));
    expect(await screen.findByText("The assignment plan changed since the preview. Preview it again.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByRole("button", { name: "Cancel private draft" })).toBeVisible();
    expect(onReleased).not.toHaveBeenCalled();
  });
  it("a released batch cannot be re-released: staging returns instead of the release controls", async () => {
    api.staffRequest.mockResolvedValue({ ...draft, state: "released" });
    batch({ resumeBatchId: 21 });
    fireEvent.click(screen.getByRole("button", { name: "Resume private batch #21" }));
    expect(await screen.findByRole("button", { name: "Stage private decisions" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Release this batch" })).toBeNull();
  });
  it("sends one stage command while the first is in flight", async () => {
    const wait = never();
    api.staffRequest.mockReturnValue(wait.promise);
    batch();
    fireEvent.click(screen.getByRole("button", { name: "Stage private decisions" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Stage private decisions" })).toBeDisabled());
    expect(api.staffRequest).toHaveBeenCalledTimes(1);
    wait.finish(draft);
  });
});
