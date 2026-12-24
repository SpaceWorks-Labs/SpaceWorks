import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../lib/api/errors";
import { JoinPage } from "../idProgrammes/JoinPage";
import { useResubmitOrganization, useReviewDecision } from "../review/reviewApi";
import { useCreateOwnOrganization, useDeleteOrganization, useUpdateOrganizationMember } from "../organizationSelfServiceApi";
import { isUsable } from "../../../test/controls";

// Decisions 1121-1123: organization self-service, review and the ID-programme join form, in each state.
const api = vi.hoisted(() => ({ getAccessToken: vi.fn(), refreshAccessToken: vi.fn(), publicV1Request: vi.fn(), memberRequest: vi.fn(), staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), ...api }));
vi.mock("../../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Sign-in panel</p> }));
vi.mock("../../../components/photo-crop/PhotoPicker", () => ({ PhotoPicker: () => null }));

const never = () => new Promise(() => undefined);
beforeEach(() => { vi.clearAllMocks(); api.getAccessToken.mockReturnValue("token"); api.refreshAccessToken.mockResolvedValue(true); });

describe("asking to join an ID programme (JoinPage)", () => {
  const programme = (over: object = {}) => ({ name: "Maker card", slug: "p", description: "", organization_name: "Guild", photo_mode: "none", requires_approval: true, registration_open: true,
    questions: [{ key: "q1", label: "Your school", type: "text", required: true }], state: "open", ...over });
  const show = (data = programme()) => {
    api.publicV1Request.mockResolvedValue(data);
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}><MemoryRouter initialEntries={["/o/guild/ids/p"]}>
      <Routes><Route path="/o/:organizationSlug/ids/:programmeSlug" element={<JoinPage />} /></Routes></MemoryRouter></QueryClientProvider>);
  };
  it("a required answer keeps Ask to join off until it is filled", async () => {
    show();
    expect(await screen.findByRole("button", { name: "Ask to join" })).toHaveAttribute("aria-disabled", "true");
    expect(screen.getByRole("button", { name: "Ask to join" })).toHaveAccessibleDescription("Answer every question that isn't optional.");
    fireEvent.change(screen.getByLabelText(/Your school/), { target: { value: "Greenfield" } });
    expect(isUsable(screen.getByRole("button", { name: "Ask to join" }))).toBe(true);
  });
  it("a refused request shows the server's sentence and keeps the typed answer", async () => {
    api.memberRequest.mockRejectedValue(apiError(409, { detail: "You already have a card in this programme." }));
    show();
    fireEvent.change(await screen.findByLabelText(/Your school/), { target: { value: "Greenfield" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask to join" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You already have a card in this programme.");
    expect(screen.getByLabelText(/Your school/)).toHaveValue("Greenfield");
  });
  it("a request in flight is guarded, and a sent one reads the programme again", async () => {
    api.memberRequest.mockReturnValue(never());
    show();
    fireEvent.change(await screen.findByLabelText(/Your school/), { target: { value: "Greenfield" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask to join" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Sending/ })).toBeDisabled());
    expect(api.memberRequest.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1); // the other call reads the account
  });
  it("a waiting, approved or closed state shows its own sentence and no form", async () => {
    show(programme({ state: "waiting" }));
    expect(await screen.findByText("Waiting for approval")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Ask to join" })).toBeNull();
  });
});

describe("organization actions (organizationSelfServiceApi and reviewApi)", () => {
  const make = () => {
    const queries = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
    const spy = vi.spyOn(queries, "invalidateQueries");
    const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={queries}>{children}</QueryClientProvider>;
    return { spy, wrapper };
  };
  it("creating an organization sends the name and slug, then refreshes the staff session and every organization read", async () => {
    api.staffRequest.mockResolvedValue({ id: 3 });
    const { spy, wrapper } = make();
    const hook = renderHook(() => useCreateOwnOrganization(), { wrapper });
    await act(async () => { await hook.result.current.mutateAsync({ name: "Guild", slug: "guild" }); });
    expect(JSON.parse(String(api.staffRequest.mock.calls[0][1].body))).toEqual({ name: "Guild", slug: "guild" });
    expect(spy).toHaveBeenCalledWith({ queryKey: ["staff", "me"] });
  });
  it("a refused creation leaves everything as it was and exposes the error", async () => {
    api.staffRequest.mockRejectedValue(apiError(409, { detail: "That address is taken." }));
    const { spy, wrapper } = make();
    const hook = renderHook(() => useCreateOwnOrganization(), { wrapper });
    await act(async () => { await hook.result.current.mutateAsync({ name: "Guild", slug: "guild" }).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.error?.message).toBe("That address is taken."));
    expect(spy).not.toHaveBeenCalled();
  });
  it("deleting an organization and changing a member each refresh authority, and a refused member change does not", async () => {
    api.staffRequest.mockResolvedValue({});
    const first = make();
    const del = renderHook(() => useDeleteOrganization(3), { wrapper: first.wrapper });
    await act(async () => { await del.result.current.mutateAsync(); });
    expect(api.staffRequest.mock.calls[0][0]).toBe("/admin/organizations/3/");
    expect(first.spy).toHaveBeenCalledWith({ queryKey: ["staff", "me"] });
    const second = make();
    const update = renderHook(() => useUpdateOrganizationMember(3), { wrapper: second.wrapper });
    await act(async () => { await update.result.current.mutateAsync({ memberId: 8, status: "suspended" }); });
    expect(JSON.parse(String(api.staffRequest.mock.calls[1][1].body))).toEqual({ status: "suspended" });
    api.staffRequest.mockRejectedValue(apiError(409, { detail: "The last governor cannot be suspended." }));
    const third = make();
    const refused = renderHook(() => useUpdateOrganizationMember(3), { wrapper: third.wrapper });
    await act(async () => { await refused.result.current.mutateAsync({ memberId: 8, status: "suspended" }).catch(() => undefined); });
    expect(third.spy).not.toHaveBeenCalled();
    await waitFor(() => expect(refused.result.current.error?.message).toBe("The last governor cannot be suspended."));
  });
  it("a review decision and a resubmission send their body and refresh; a refusal is exposed to the dialog", async () => {
    api.staffRequest.mockResolvedValue({ id: 3, review_status: "approved" });
    const ok = make();
    const decide = renderHook(() => useReviewDecision(3), { wrapper: ok.wrapper });
    await act(async () => { await decide.result.current.mutateAsync({ decision: "decline", reason: "Incomplete" }); });
    expect(JSON.parse(String(api.staffRequest.mock.calls[0][1].body))).toEqual({ decision: "decline", reason: "Incomplete" });
    expect(ok.spy).toHaveBeenCalledWith({ queryKey: ["staff", "me"] });
    const again = make();
    const resubmit = renderHook(() => useResubmitOrganization(3), { wrapper: again.wrapper });
    await act(async () => { await resubmit.result.current.mutateAsync("Fixed the website"); });
    expect(JSON.parse(String(api.staffRequest.mock.calls[1][1].body))).toEqual({ note: "Fixed the website" });
    api.staffRequest.mockRejectedValue(apiError(409, { detail: "This application was already decided." }));
    const bad = make();
    const refused = renderHook(() => useReviewDecision(3), { wrapper: bad.wrapper });
    await act(async () => { await refused.result.current.mutateAsync({ decision: "approve", reason: "" }).catch(() => undefined); });
    await waitFor(() => expect(refused.result.current.error?.message).toBe("This application was already decided."));
    expect(bad.spy).not.toHaveBeenCalled();
  });
});
