import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { downloadStaffFile, staffRequest, StructuredApiError } from "../../../../lib/api";
import { reportItem } from "../../../../test/analyticsFixtures";
import { EmailLogPanel } from "../EmailLogPanel";
import { EmailTemplateEditor, type TemplateDetail } from "../EmailTemplateEditor";
import { OperationsReportExports } from "../OperationsReportExports";
import { ReportSchedules } from "../ReportSchedules";
import type { ReportSchedule } from "../reportSchedulesApi";
import { ServerReportViews } from "../ServerReportViews";
import type { ReportViewState } from "../reportViewsApi";
import type { Makerspace } from "../shared";
import { SavedViewsMenu } from "../../SavedViewsMenu";
import { StaffListContext } from "../../StaffListContext";

vi.mock("../../../../lib/api", async original => ({ ...await original<typeof import("../../../../lib/api")>(),
  staffRequest: vi.fn<typeof staffRequest>(), downloadStaffFile: vi.fn<typeof downloadStaffFile>(),
}));

const request = vi.mocked(staffRequest);
const download = vi.mocked(downloadStaffFile);
const space: Makerspace = { id: 7, name: "Lab", slug: "lab", public_code: "LAB", telegram_group_chat_id: "",
  frontend_domain: null, hidden_from_central_directory: false };

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
  return { client, invalidate };
}

const emailPath = "/admin/makerspace/7/email-logs";
const failed = { id: 3, to_email: "member@example.org", subject: "Request accepted", stream: "hardware",
  event: "accepted", audience: "members", status: "failed", error: "SMTP was unavailable.", attempts: 1,
  created_at: "2026-11-01T00:00:00Z", sent_at: null, can_retry: true };
const emailList = (log = failed) => ({ count: 1, next: null, previous: null, results: [log] });

beforeEach(() => { request.mockReset(); download.mockReset(); });

it("retries the chosen email delivery once and reloads the scoped log", async () => {
  let complete = () => {};
  let delivered = false;
  const sent = { ...failed, status: "sent", error: "", can_retry: false };
  request.mockImplementation(async (path, init) => {
    if (path === `${emailPath}/3/retry` && init?.method === "POST") {
      await new Promise<void>(resolve => { complete = resolve; });
      delivered = true;
      return sent;
    }
    if (path === `${emailPath}?page=1`) return emailList(delivered ? sent : failed);
    throw new Error(`Unexpected ${path}`);
  });
  const { invalidate } = mount(<EmailLogPanel makerspace={space} />);
  const retry = await screen.findByRole("button", { name: "Retry" });
  fireEvent.click(retry);
  await waitFor(() => expect(retry).toBeDisabled());
  fireEvent.click(retry);
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual([[`${emailPath}/3/retry`, { method: "POST" }]]);
  complete();
  await waitFor(() => expect(screen.queryByRole("button", { name: "Retry" })).toBeNull());
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["email-logs", 7] });
  expect(request.mock.calls.filter(([path]) => path === `${emailPath}?page=1`)).toHaveLength(2);
});

it("offers no Retry on a failed row the server says cannot be sent again", async () => {
  request.mockResolvedValue(emailList({ ...failed, can_retry: false }));
  mount(<EmailLogPanel makerspace={space} />);
  expect(await screen.findByText(failed.to_email, { exact: false })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("shows a concealed email retry refusal without retrying the mutation", async () => {
  request.mockImplementation(async (_path, init) => {
    if (init?.method === "POST") throw new StructuredApiError(404, { code: "not_found", detail: "Not found." });
    return emailList();
  });
  const { client, invalidate } = mount(<EmailLogPanel makerspace={space} />);
  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
  expect(await screen.findByText("This item doesn't exist or you can't access it.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 404, code: "not_found" });
  expect(screen.queryByText("Not found.")).toBeNull();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(invalidate).not.toHaveBeenCalled();
});

const templateBase = "/admin/makerspace/7/email-templates";
const templatePath = `${templateBase}/hardware/members/accepted`;
const template: TemplateDetail = { stream: "hardware", audience: "members", key: "accepted", label: "Request accepted", is_active: true,
  is_overridden: true, can_edit_space_default: true, overridable_types: [], description: "Sent after approval.", fields: [],
  subject: "Ready", text_body: "Hello", html_body: "", default_subject: "Ready", default_text: "Hello", default_html: "" };

function renderTemplate() {
  return mount(<EmailTemplateEditor makerspaceId={7} selected={{ stream: "hardware", audience: "members", key: "accepted",
    machineType: null, canEditSpaceDefault: true, overridableTypes: [] }} onSelectMachineType={vi.fn<() => void>()} />);
}

it("patches the email template draft and refreshes its detail and list", async () => {
  const fieldError = "Ensure this field has no more than 200 characters.";
  let attempts = 0;
  let saved = template;
  request.mockImplementation(async (path, init) => {
    if (path === `${templateBase}/preview`) return template;
    if (init?.method === "PATCH") {
      if (++attempts === 1) throw new StructuredApiError(400, { subject: [fieldError] });
      saved = { ...template, subject: "Ready for collection" };
    }
    return saved;
  });
  const { client, invalidate } = renderTemplate();
  const subject = await screen.findByRole("textbox", { name: "Subject" });
  await waitFor(() => expect(subject).toHaveValue("Ready"));
  fireEvent.change(subject, { target: { value: "Ready for collection" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText(fieldError)).toBeVisible();
  expect(subject).toHaveAccessibleDescription(fieldError);
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(invalidate.mock.calls).toEqual([
    [{ queryKey: ["email-templates", 7] }], [{ queryKey: ["email-template", 7, "hardware", "members", "accepted", "space"] }],
  ]));
  expect(request.mock.calls.filter(([, init]) => init?.method === "PATCH")).toEqual(Array.from({ length: 2 }, () => [
    templatePath, { method: "PATCH", body: '{"subject":"Ready for collection"}' },
  ]));
});

it("discloses the email reset consequence and sends nothing on Cancel", async () => {
  request.mockResolvedValue(template);
  const { invalidate } = renderTemplate();
  await screen.findByRole("textbox", { name: "Subject" });
  const open = async () => {
    fireEvent.click(screen.getByRole("button", { name: "More actions" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: /Reset to built-in default/ }));
    return screen.getByRole("dialog", { name: "Reset email template?" });
  };
  let dialog = await open();
  expect(dialog).toHaveAccessibleDescription("Reset this email template to the built-in default?");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request.mock.calls.filter(([path]) => path.endsWith("/reset"))).toEqual([]);
  dialog = await open();
  fireEvent.click(within(dialog).getByRole("button", { name: "Reset template" }));
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["email-templates", 7] }));
  expect(request.mock.calls.filter(([path]) => path.endsWith("/reset"))).toEqual([[`${templatePath}/reset`, { method: "POST" }]]);
});

it("keeps the selected export format on Retry and withholds Retry for a 403", async () => {
  download.mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Exports are unavailable." }))
    .mockRejectedValueOnce(new StructuredApiError(403, { code: "permission_denied", detail: "You cannot export this report." }));
  const { client, invalidate } = mount(<OperationsReportExports reports={[reportItem("most-lent", { title: "Most lent", allowed_formats: ["csv"] })]}
    selectedReport="most-lent" onSelect={vi.fn<() => void>()} reportsBase="/admin/makerspace/7/reports" dateSuffix=""
    grain="day" aggregate={false} />);
  fireEvent.click(screen.getByRole("button", { name: "CSV" }));
  expect(await screen.findByText("Exports are unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("You cannot export this report.")).toBeVisible();
  expect(client.getMutationCache().getAll()[1].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(download.mock.calls).toEqual(Array.from({ length: 2 }, () => ["/admin/makerspace/7/reports/most-lent/export?format=csv&grain=day", "most-lent.csv"]));
  expect(invalidate).not.toHaveBeenCalled();
});

it("keeps the saved list view draft through validation and shows a permission refusal without Retry", async () => {
  const detail = "Ensure this field has no more than 80 characters.";
  const errors = [new StructuredApiError(400, { name: [detail] }),
    new StructuredApiError(403, { code: "permission_denied", detail: "You cannot save this view." })];
  request.mockImplementation(async (_path, init) => {
    if (init?.method) throw errors.shift();
    return { count: 0, next: null, previous: null, results: [] };
  });
  const { client, invalidate } = mount(<StaffListContext.Provider value={{ ownerName: "manager", canShare: true }}>
    <SavedViewsMenu makerspaceId={7} entity="inventory" state={{ q: "drill" }} onRestore={vi.fn<() => void>()} />
  </StaffListContext.Provider>);
  fireEvent.click(screen.getByRole("button", { name: "Views" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Save current view…" }));
  const name = screen.getByLabelText("View name");
  fireEvent.change(name, { target: { value: "  Drills  " } });
  fireEvent.click(screen.getByRole("button", { name: "Save view" }));
  expect(await screen.findByText(detail)).toBeVisible();
  expect(name).toHaveAccessibleDescription(detail);
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  fireEvent.click(screen.getByRole("button", { name: "Save view" }));
  expect(await screen.findByText("You cannot save this view.")).toBeVisible();
  expect(client.getMutationCache().getAll()[1].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(name).toHaveValue("  Drills  ");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual(Array.from({ length: 2 }, () => [
    "/admin/makerspaces/7/saved-views", { method: "POST", body: '{"entity":"inventory","name":"Drills","shared":false,"state":{"q":"drill"}}' },
  ]));
  expect(invalidate).not.toHaveBeenCalled();
});

it("cancels report view deletion, then keeps a concealed refusal inside confirmation", async () => {
  const state: ReportViewState = { report_key: "membership-revenue", grain: "month", filters: {}, columns: ["mrr"] };
  request.mockImplementation(async (_path, init) => {
    if (init?.method) throw new StructuredApiError(404, { code: "not_found", detail: "Not found." });
    return { count: 1, next: null, previous: null, results: [{ id: 3, name: "Board report", shared: false, state }] };
  });
  const { client, invalidate } = mount(<ServerReportViews makerspaceId={7} state={state} fields={["mrr"]}
    onApply={vi.fn<() => void>()} onColumns={vi.fn<() => void>()} />);
  const launch = await screen.findByRole("button", { name: "Delete Board report" });
  fireEvent.click(launch);
  let dialog = screen.getByRole("dialog", { name: "Delete saved view" });
  expect(dialog).toHaveAccessibleDescription("Delete Board report? The saved filters and columns will be removed.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual([]);
  fireEvent.click(launch);
  dialog = screen.getByRole("dialog", { name: "Delete saved view" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Delete saved view" }));
  expect(await within(dialog).findByText("This item doesn't exist or you can't access it.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 404, code: "not_found" });
  expect(within(dialog).queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual([["/admin/makerspaces/7/saved-report-views/3", { method: "DELETE" }]]);
  expect(invalidate).not.toHaveBeenCalled();
});

it("cancels schedule deletion and retries only the outage inside confirmation", async () => {
  const schedule: ReportSchedule = { id: 3, makerspace: 7, report_key: "most-lent", filters: { window_days: 7 }, grain: "day",
    format: "xlsx", cadence: "weekly", next_run_at: "2026-12-08T06:00:00Z", last_run_at: null, is_active: true, destination: null,
    recipient_emails: ["ops@example.com"], created_by: 1, created_at: "2026-11-01", updated_at: "2026-11-01", last_delivery: null };
  const errors = [new StructuredApiError(503, { code: "service_unavailable", detail: "Reports are temporarily unavailable." }),
    new StructuredApiError(403, { code: "permission_denied", detail: "You cannot delete this schedule." })];
  request.mockImplementation(async (path, init) => {
    if (init?.method === "DELETE") throw errors.shift();
    return path.includes("/report-schedules?") ? { count: 1, next: null, previous: null, results: [schedule] } : [];
  });
  const { client, invalidate } = mount(<ReportSchedules makerspaceId={7} reports={[reportItem("most-lent", { title: "Most lent" })]} />);
  const open = async () => {
    fireEvent.click(await screen.findByRole("button", { name: "Actions for Most lent" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Delete" }));
    return screen.getByRole("dialog", { name: "Delete schedule" });
  };
  let dialog = await open();
  expect(dialog).toHaveAccessibleDescription("Delete the Most lent schedule? Its stored deliveries are removed too.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual([]);
  dialog = await open();
  fireEvent.click(within(dialog).getByRole("button", { name: "Delete schedule" }));
  expect(await within(dialog).findByText("Reports are temporarily unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Retry" }));
  expect(await within(dialog).findByText("You cannot delete this schedule.")).toBeVisible();
  expect(client.getMutationCache().getAll()[1].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(within(dialog).queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual(Array.from({ length: 2 }, () => ["/admin/report-schedules/3", { method: "DELETE" }]));
  expect(invalidate).not.toHaveBeenCalled();
});
