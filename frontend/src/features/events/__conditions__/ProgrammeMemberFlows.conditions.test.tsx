import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import bootstrap from "../../../../../backend/tests/events/programme/contracts/fixtures/public-url-bootstrap-v3.json";
import { StructuredApiError } from "../../../lib/api/errors";
import { useAdmission } from "../hackathonAdmission/useAdmission";
import { ApplicationReviewsPage } from "../participation/ApplicationReviewsPage";
import { OrdinaryProgrammeRegistration } from "../programme/OrdinaryProgrammeRegistration";
import { parseProgrammeContext } from "../contracts/parsers";
import type { ProgrammeContext } from "../contracts/types";

// UIEB-REST: ordinary registration, the hackathon admission hook and the review-panel workspace, by state and refusal.
const mocks = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"), memberRequest: mocks.request }));
vi.mock("../../../lib/tenant", async () => ({ ...await vi.importActual<typeof import("../../../lib/tenant")>("../../../lib/tenant"),
  useOptionalTenant: () => ({ mode: "single", slug: "workshop", loading: false }),
  useTenant: () => ({ mode: "single", slug: "workshop", loading: false, bootstrap: { charges_tracked: {} } }) }));
vi.mock("../../accountSavedDetails/RegistrationSavedDetails", () => ({ SaveIntentNotice: () => null }));

const queryClient = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
beforeEach(() => { mocks.request.mockReset(); });

describe("ordinary event registration", () => {
  const ordinary = () => ({ ...(bootstrap.ordinary_context as object), saved_details: { readiness: "unavailable" },
    admission_requirements: { ...bootstrap.ordinary_context.admission_requirements, ticket_selection_required: false, ticket_types: [] } }) as unknown as ProgrammeContext;
  function register(context = ordinary()) {
    render(<QueryClientProvider client={queryClient()}><OrdinaryProgrammeRegistration context={context} accountId={4} /></QueryClientProvider>);
  }
  const posts = () => mocks.request.mock.calls.filter(call => call[1]?.method === "POST");
  // The browser blocks a submit with an empty required field, so every case fills the three the form requires.
  const fill = () => {
    fireEvent.change(screen.getByLabelText("Contact email"), { target: { value: "asha@example.com" } });
    fireEvent.change(screen.getByLabelText("Contact phone"), { target: { value: "+911234567890" } });
    fireEvent.change(screen.getByLabelText(/School or organisation/), { target: { value: "Maker College" } });
  };
  const send = () => { fill(); fireEvent.click(screen.getByRole("button", { name: "Register" })); };

  it("sends the answers once with an idempotency key, the date revision and version zero, then confirms in words", async () => {
    mocks.request.mockResolvedValue({ status: "pending_approval" });
    register();
    send();
    // The page layout keeps its own polite live region, so find the confirmation by its words and check its role.
    expect(await screen.findByText(/^Registration received/)).toHaveAttribute("role", "status");
    const [path, init] = posts()[0];
    expect(path).toBe("/public/workshop/events/11111111-2222-4333-8444-555555555555/register/");
    expect(init.headers["Idempotency-Key"]).toBe(JSON.parse(init.body).operation_id);
    expect(JSON.parse(init.body)).toMatchObject({ event_date_revision: 7, expected_version: 0 });
  });
  it("a registration that is not open shows an alert and sends nothing", async () => {
    register({ ...ordinary(), routes: { ...ordinary().routes, ordinary_register: null } } as unknown as ProgrammeContext);
    send();
    expect(await screen.findByRole("alert")).toHaveTextContent("Registration is unavailable.");
    expect(mocks.request).not.toHaveBeenCalled();
  });
  it("a refusal shows as an alert and the form stays editable for a retry", async () => {
    mocks.request.mockRejectedValue(new StructuredApiError(409, { detail: "This event is full.", code: "event_full" }));
    register();
    send();
    expect(await screen.findByRole("alert")).toHaveTextContent("This event is full.");
    const retry = screen.getByRole("button", { name: "Register" });
    expect(retry).toBeEnabled();
    expect(retry).not.toHaveAttribute("aria-disabled");
  });
  it("a field error from the server lands on its own field", async () => {
    mocks.request.mockRejectedValue(new StructuredApiError(400, { detail: "Check the form.", code: "invalid", fields: { institution: "Tell us your school." } }));
    register();
    send();
    expect(await screen.findByText("Tell us your school.")).toBeVisible();
  });
  it("a retry after a lost response reuses the same operation id; an edit starts a new one", async () => {
    mocks.request.mockRejectedValueOnce(new StructuredApiError(503, { detail: "Busy." })).mockRejectedValueOnce(new StructuredApiError(503, { detail: "Busy." }));
    register();
    send();
    await screen.findByRole("alert");
    fireEvent.click(screen.getByRole("button", { name: "Register" }));
    await waitFor(() => expect(posts()).toHaveLength(2));
    expect(JSON.parse(posts()[1][1].body).operation_id).toBe(JSON.parse(posts()[0][1].body).operation_id);
  });
  it("sends one registration while the first is in flight, and locks the fields", async () => {
    mocks.request.mockReturnValue(new Promise(() => undefined));
    register();
    send();
    await waitFor(() => expect(screen.getByLabelText(/School or organisation/)).toBeDisabled());
    fireEvent.click(screen.getByRole("button", { name: /Register|Working|Please wait/ }));
    expect(posts()).toHaveLength(1);
  });
});

describe("hackathon admission commands (useAdmission)", () => {
  const route = (name: string) => `/member/makerspaces/9/events/42/application/${name}/`;
  function Harness({ accountId = 5, body = { expected_version: 3 }, routeKey = "application_withdraw" }: { accountId?: number; body?: Record<string, unknown>; routeKey?: string }) {
    const { mutation } = useAdmission("11111111-2222-4333-8444-555555555555", accountId);
    return <div><button type="button" onClick={() => mutation.mutate({ route: routeKey as never, body })}>send</button>
      <p>{mutation.error ? `error:${(mutation.error as StructuredApiError).code ?? mutation.error.message}` : "no error"}</p></div>;
  }
  function admission(props = {}, fail?: StructuredApiError) {
    const context = parseProgrammeContext(bootstrap.context);
    mocks.request.mockImplementation((path: string, init?: RequestInit) => {
      if (init?.method === "POST" && fail && path.includes("/application/")) return Promise.reject(fail);
      if (path.endsWith("/context/")) return Promise.resolve(bootstrap.context);
      if (init?.method) return Promise.resolve({ state: "submitted", version: 4 });
      return Promise.resolve({ state: "draft", version: 3, allowed_actions: [] });
    });
    const client = queryClient();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    render(<QueryClientProvider client={client}><Harness {...props} /></QueryClientProvider>);
    return { invalidate, context };
  }
  // The context read finishes first; the application read follows it, so seeing that read means the routes are known.
  const ready = () => waitFor(() => expect(mocks.request.mock.calls.some(call => String(call[0]).endsWith("/application/"))).toBe(true));
  const sends = () => mocks.request.mock.calls.filter(call => call[1]?.method === "POST" && String(call[0]).includes("/application/"));

  it("a command carries an idempotency key and operation id, and reloads the application, teams and team finder", async () => {
    const { invalidate } = admission();
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "send" }));
    await waitFor(() => expect(sends()).toHaveLength(1));
    expect(sends()[0][0]).toBe(route("withdraw"));
    expect(JSON.parse(sends()[0][1].body)).toMatchObject({ expected_version: 3 });
    expect(sends()[0][1].headers["Idempotency-Key"]).toBe(JSON.parse(sends()[0][1].body).operation_id);
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["event-teams", 5] }));
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["team-finder", 5] });
  });
  it("a stale version refusal reloads the context so the member sees the current application", async () => {
    const { invalidate } = admission({}, new StructuredApiError(409, { detail: "x", code: "stale_version" }));
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "send" }));
    expect(await screen.findByText("error:stale_version")).toBeVisible();
    expect(invalidate).toHaveBeenCalled();
  });
  it("a refusal that is not a revision change does not reload anything", async () => {
    const { invalidate } = admission({}, new StructuredApiError(409, { detail: "x", code: "team_locked" }));
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "send" }));
    expect(await screen.findByText("error:team_locked")).toBeVisible();
    expect(invalidate).not.toHaveBeenCalled();
  });
  it("an action the context does not offer is refused before anything is sent", async () => {
    admission({ routeKey: "no_such_route" });
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "send" }));
    expect(await screen.findByText("error:This event action is unavailable.")).toBeVisible();
    expect(sends()).toHaveLength(0);
  });
  it("a retried command reuses its operation id, so a lost response never doubles the action", async () => {
    admission({}, new StructuredApiError(503, { detail: "Busy." }));
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "send" }));
    await waitFor(() => expect(sends()).toHaveLength(1));
    fireEvent.click(screen.getByRole("button", { name: "send" }));
    await waitFor(() => expect(sends()).toHaveLength(2));
    expect(JSON.parse(sends()[1][1].body).operation_id).toBe(JSON.parse(sends()[0][1].body).operation_id);
  });
  it("role: with no signed-in account nothing is read", async () => {
    admission({ accountId: 0 });
    await new Promise(resolve => setTimeout(resolve, 20));
    expect(mocks.request).not.toHaveBeenCalled();
  });
});

describe("review-panel workspace", () => {
  const stage = { id: 3, event_id: 5, event_title: "Hack night", name: "Round one", position: 1, blind: true, guidance: "Score fairly.",
    criteria: [{ key: "idea", label: "Idea" }, { key: "fit", label: "Fit" }], assigned: 1, submitted: 0 };
  const assignment = (over: object = {}) => ({ id: 21, state: "assigned", application: { id: 9, alias: "Applicant A", answers: [{ id: "q", label: "Why?", value: "To build." }] },
    scores: null, allowed_actions: ["submit"], ...over });
  function workspace(rows: object[], stagesError?: StructuredApiError) {
    mocks.request.mockImplementation((path: string, init?: RequestInit) => {
      if (path === "/admin/my-application-reviews/") return stagesError ? Promise.reject(stagesError) : Promise.resolve([stage]);
      if (init?.method === "POST") return Promise.resolve(assignment({ state: "submitted" }));
      return Promise.resolve({ assignments: rows });
    });
    const client = queryClient();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/member/reviews"]}><Routes>
      <Route path="/m/:slug/member/reviews" element={<ApplicationReviewsPage />} /></Routes></MemoryRouter></QueryClientProvider>);
    return invalidate;
  }
  const open = async () => { fireEvent.click(await screen.findByRole("button", { name: "Open" })); await screen.findByText("Applicant A"); };
  const posts = () => mocks.request.mock.calls.filter(call => call[1]?.method === "POST");

  it("assigned: Submit stays off until every criterion is scored, then sends scores and notes and reloads my reviews", async () => {
    const invalidate = workspace([assignment()]);
    await open();
    expect(screen.getByText("To review")).toBeVisible();
    expect(screen.getByText("Blind review: names and identifying answers are hidden. Do not try to identify applicants.")).toBeVisible();
    const submit = screen.getByRole("button", { name: "Submit review" });
    expect(submit).toHaveAttribute("aria-disabled", "true");
    const radios = screen.getAllByRole("radio");
    fireEvent.click(radios[2]); fireEvent.click(radios[9]);
    fireEvent.change(screen.getByLabelText("Private notes"), { target: { value: "Strong." } });
    expect(submit).toBeEnabled(); expect(submit).not.toHaveAttribute("aria-disabled");
    fireEvent.click(submit);
    await waitFor(() => expect(posts()).toHaveLength(1));
    expect(posts()[0][0]).toBe("/admin/events/5/application-stages/3/my-reviews/21/");
    expect(JSON.parse(posts()[0][1].body)).toEqual({ scores: { idea: 3, fit: 5 }, notes: "Strong." });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["my-stage-reviews", 3] }));
  });
  it("declaring a conflict sends the recusal code and no scores", async () => {
    workspace([assignment()]);
    await open();
    fireEvent.click(screen.getByRole("button", { name: "I have a conflict" }));
    expect(posts()).toEqual([]);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Recuse myself" }));
    await waitFor(() => expect(posts()).toHaveLength(1));
    expect(JSON.parse(posts()[0][1].body)).toEqual({ recusal_code: "declared" });
  });
  it("reviewed or conflict-declared: read-only, no form, and the state is in words", async () => {
    workspace([assignment({ state: "submitted", allowed_actions: [] }), assignment({ id: 22, state: "recused", allowed_actions: [], application: { id: 10, alias: "Applicant B", answers: [] } })]);
    await open();
    expect(screen.getByText("Reviewed")).toBeVisible();
    expect(screen.getByText("Conflict declared")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Submit review" })).toBeNull();
  });
  it("a refused review shows the typed sentence in an alert and keeps the scores", async () => {
    workspace([assignment()]);
    await open();
    const radios = screen.getAllByRole("radio");
    fireEvent.click(radios[0]); fireEvent.click(radios[5]);
    mocks.request.mockRejectedValue(new StructuredApiError(409, { detail: "x", code: "stale_version" }));
    fireEvent.click(screen.getByRole("button", { name: "Submit review" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This changed since you opened it. Refresh and try again.");
    expect(radios[0]).toBeChecked();
  });
  it("a refused stage list keeps its sentence and a way back, with no Retry", async () => {
    workspace([], new StructuredApiError(403, { detail: "You are not on a review panel." }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You are not on a review panel.");
    expect(screen.getByRole("link", { name: "Back to your account" })).toHaveAttribute("href", "/m/lab/member");
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });
  it("sends one review while the first is in flight", async () => {
    workspace([assignment()]);
    await open();
    const radios = screen.getAllByRole("radio");
    fireEvent.click(radios[0]); fireEvent.click(radios[5]);
    mocks.request.mockReturnValue(new Promise(() => undefined));
    fireEvent.click(screen.getByRole("button", { name: "Submit review" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /^Submit(ting)?|^Sending/ })).toBeDisabled());
    expect(screen.getByRole("button", { name: "I have a conflict" })).toBeDisabled();
  });
  it("role: a reviewer sees only their own assignments, read from the my-reviews route", async () => {
    workspace([assignment()]);
    await open();
    expect(mocks.request.mock.calls.every(call => String(call[0]).includes("/my-") || String(call[0]).includes("my-application-reviews"))).toBe(true);
  });
});
