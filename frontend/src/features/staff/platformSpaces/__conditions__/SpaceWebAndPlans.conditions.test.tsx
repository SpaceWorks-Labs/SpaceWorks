import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { BulkPlanAssign } from "../BulkPlanAssign";
import { SubdomainProvisionSection } from "../SubdomainProvisionSection";
import type { HealthCard } from "../spacesApi";

// UIEB-EP: platform edits on spaces: the web address (subdomain) and bulk plan assignment. Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

function client() {
  const c = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } } });
  return { c, invalidate: vi.spyOn(c, "invalidateQueries") };
}
beforeEach(() => { api.staffRequest.mockReset(); });

const space = (over: object = {}) => ({ id: 4, frontend_domain: null, platform_hosting: true, is_platform_subdomain: false, ...over });
function web(read: unknown) {
  api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? Promise.resolve(space({ frontend_domain: "alpha.example.test", is_platform_subdomain: true })) : read instanceof Error ? Promise.reject(read) : Promise.resolve(read));
  const { c, invalidate } = client();
  render(<QueryClientProvider client={c}><SubdomainProvisionSection makerspaceId={4} /></QueryClientProvider>);
  return invalidate;
}

describe("web address of a space by state", () => {
  it("a space that is not platform-hosted offers no subdomain form", async () => {
    web(space({ platform_hosting: false }));
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Provision subdomain" })).toBeNull();
  });
  it("a suspended or archived space (404) offers nothing", async () => {
    web(new StructuredApiError(404, { detail: "Not found." }));
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Provision subdomain" })).toBeNull();
  });
  it("a custom domain is warned about before it is replaced", async () => {
    web(space({ frontend_domain: "lab.example.org" }));
    expect(await screen.findByText("This replaces the custom domain lab.example.org.")).toBeVisible();
  });
  it("a taken label is shown on the label field, not in a general alert, and the typed label stays", async () => {
    web(space());
    const input = await screen.findByLabelText("Subdomain label");
    api.staffRequest.mockRejectedValue(new StructuredApiError(400, { label: ["That label is already taken."] }));
    fireEvent.change(input, { target: { value: "alpha" } });
    fireEvent.click(screen.getByRole("button", { name: "Provision subdomain" }));
    expect(await screen.findByText("That label is already taken.")).toBeVisible();
    expect(input).toHaveValue("alpha");
    expect(input).toHaveAttribute("aria-invalid", "true");
  });
  it("success reloads the health list and clears the label", async () => {
    const invalidate = web(space());
    const input = await screen.findByLabelText("Subdomain label");
    fireEvent.change(input, { target: { value: "alpha" } });
    fireEvent.click(screen.getByRole("button", { name: "Provision subdomain" }));
    await waitFor(() => expect(invalidate).toHaveBeenCalled());
    await waitFor(() => expect(screen.getByLabelText("New subdomain label")).toHaveValue(""));
  });
  it("provisions once while the request is in flight, even if the form is submitted again", async () => {
    web(space());
    const input = await screen.findByLabelText("Subdomain label");
    let finish: (value: unknown) => void = () => undefined;
    api.staffRequest.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    fireEvent.change(input, { target: { value: "alpha" } });
    fireEvent.submit(input.closest("form")!);
    await waitFor(() => expect(screen.getByRole("button", { name: /Provisioning/ })).toBeDisabled());
    fireEvent.submit(input.closest("form")!);
    expect(api.staffRequest.mock.calls.filter(call => call[1]?.method === "POST")).toHaveLength(1);
    finish(space());
  });
});

const card = (id: number, name: string, hosted: boolean) => ({ id, name, slug: name.toLowerCase(), hosted, hosting_type: hosted ? "hosted" : "own" }) as unknown as HealthCard;
function bulk(cards: HealthCard[]) {
  api.staffRequest.mockImplementation((path: string, init?: RequestInit) => path.includes("plan-bulk") ? (init?.method === "POST" ? Promise.resolve({ assigned: 2, makerspace_ids: [1, 2] }) : Promise.resolve({}))
    : Promise.resolve([{ id: 9, name: "Pro", is_active: true }, { id: 10, name: "Old", is_active: false }]));
  const { c, invalidate } = client();
  render(<QueryClientProvider client={c}><BulkPlanAssign cards={cards} /></QueryClientProvider>);
  return invalidate;
}
const cards = [card(1, "Alpha", true), card(2, "Beta", true), card(3, "Gamma", false)];
const openIt = async () => { fireEvent.click(screen.getByRole("button", { name: "Give several hosted spaces a plan" })); await screen.findByRole("option", { name: "Pro" }); };

describe("bulk plan assignment", () => {
  it("own (self-run) spaces are not offered, and a page with no hosted space shows nothing", async () => {
    bulk([card(3, "Gamma", false)]);
    expect(screen.queryByRole("button", { name: "Give several hosted spaces a plan" })).toBeNull();
  });
  it("lists only hosted spaces and only active plans", async () => {
    bulk(cards);
    await openIt();
    expect(screen.getByRole("checkbox", { name: "Alpha" })).toBeVisible();
    expect(screen.queryByRole("checkbox", { name: "Gamma" })).toBeNull();
    expect(screen.queryByRole("option", { name: "Old" })).toBeNull();
  });
  it("assign needs a space and a plan, and a negative trial blocks it", async () => {
    bulk(cards);
    await openIt();
    expect(screen.getByRole("button", { name: /Assign to/ })).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox", { name: "Alpha" }));
    fireEvent.change(screen.getByLabelText("Plan"), { target: { value: "9" } });
    expect(screen.getByRole("button", { name: "Assign to 1 space" })).toBeEnabled();
    fireEvent.change(screen.getByLabelText("Trial days (optional)"), { target: { value: "-3" } });
    expect(screen.getByRole("button", { name: "Assign to 1 space" })).toBeDisabled();
  });
  it("assigning reloads the health list, the plan lists and the plan counts", async () => {
    const invalidate = bulk(cards);
    await openIt();
    fireEvent.click(screen.getByRole("checkbox", { name: "Alpha" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Beta" }));
    fireEvent.change(screen.getByLabelText("Plan"), { target: { value: "9" } });
    fireEvent.click(screen.getByRole("button", { name: "Assign to 2 spaces" }));
    fireEvent.click(screen.getByRole("button", { name: "Assign plan" }));
    expect(await screen.findByText("Plan assigned to 2 spaces.")).toBeVisible();
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["platform-hosting-plans"] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["platform-space-plan"] });
  });
  it("an all-or-nothing refusal names the space that blocked it and the cause", async () => {
    bulk(cards);
    await openIt();
    fireEvent.click(screen.getByRole("checkbox", { name: "Beta" }));
    fireEvent.change(screen.getByLabelText("Plan"), { target: { value: "9" } });
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { failed_id: 2, cause: "It is over the plan's space limit.", detail: "raw" }));
    fireEvent.click(screen.getByRole("button", { name: "Assign to 1 space" }));
    fireEvent.click(screen.getByRole("button", { name: "Assign plan" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No plans changed. Beta could not take this plan: It is over the plan's space limit.");
  });
  it("sends one assignment while the first is in flight", async () => {
    bulk(cards);
    await openIt();
    fireEvent.click(screen.getByRole("checkbox", { name: "Alpha" }));
    fireEvent.change(screen.getByLabelText("Plan"), { target: { value: "9" } });
    let finish: (value: unknown) => void = () => undefined;
    api.staffRequest.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    fireEvent.click(screen.getByRole("button", { name: "Assign to 1 space" }));
    fireEvent.click(screen.getByRole("button", { name: "Assign plan" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Saving/ })).toBeDisabled());
    expect(api.staffRequest.mock.calls.filter(call => call[1]?.method === "POST")).toHaveLength(1);
    finish({ assigned: 1, makerspace_ids: [1] });
  });
});
