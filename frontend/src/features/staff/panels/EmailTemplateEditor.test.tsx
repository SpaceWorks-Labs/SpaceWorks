import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { activatePseudoLocale, pseudo } from "../../../test/pseudoLocale";
import { EmailTemplateEditor } from "./EmailTemplateEditor";
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest: request }));
const detail = { stream: "hardware", audience: "members", key: "accepted", label: "Request accepted", is_active: true,
  is_overridden: false, can_edit_space_default: true, overridable_types: [], description: "Sent after approval.",
  fields: [{ name: "requester", description: "Borrower name" }], subject: "Ready", text_body: "Hello", html_body: "",
  default_subject: "Ready", default_text: "Hello", default_html: "" };
beforeEach(() => {
  request.mockReset();
  request.mockImplementation((url: string) => url.endsWith("/preview") ? Promise.resolve({ subject: "Ready", text_body: "Hello", html_body: "" }) : Promise.resolve(detail));
});
function open() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <MemoryRouter initialEntries={["/admin/email-templates?template=hardware:members:accepted"]}>
      <EmailTemplateEditor makerspaceId={7} selected={{ stream: "hardware", audience: "members", key: "accepted", machineType: null, canEditSpaceDefault: true, overridableTypes: [] }} onSelectMachineType={() => {}} />
    </MemoryRouter>
  </QueryClientProvider>);
}
it("translates the editor tabs and template categories", async () => {
  const restore = activatePseudoLocale(["Edit", "Preview", "Hardware", "Members"]);
  try {
    open();
    expect(await screen.findByText(pseudo("Edit"))).toBeVisible();
    expect(screen.getAllByText(pseudo("Preview")).length).toBeGreaterThan(0);
    expect(screen.getByText(content => content.includes(pseudo("Hardware")) && content.includes(pseudo("Members")))).toBeVisible();
  } finally { restore(); }
});

it("inserts merge fields in the focused body and discards without saving", async () => {
  open();
  const body = await screen.findByRole("textbox", { name: "Plain text body" });
  await waitFor(() => expect(body).toHaveValue("Hello"));
  fireEvent.focus(body);
  fireEvent.click(screen.getByRole("button", { name: "requester" }));
  expect((body as HTMLTextAreaElement).value).toContain("{{ requester }}");
  fireEvent.click(screen.getByRole("button", { name: "Discard" }));
  expect(body).toHaveValue("Hello");
  expect(request.mock.calls.filter(call => call[1]?.method === "PATCH")).toHaveLength(0);
  expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
});
it("shows a standard retry for failed previews", async () => {
  request.mockImplementation((url: string) => url.endsWith("/preview") ? Promise.reject(new Error("Renderer unavailable")) : Promise.resolve(detail));
  open();
  await screen.findByRole("textbox", { name: "Subject" });
  fireEvent.click(screen.getByRole("button", { name: "Preview" }));
  const retry = await screen.findByRole("button", { name: "Retry" });
  request.mockImplementation((url: string) => url.endsWith("/preview") ? Promise.resolve({ subject: "Rendered", text_body: "Hello", html_body: "" }) : Promise.resolve(detail));
  fireEvent.click(retry);
  expect(await screen.findByText("Rendered")).toBeInTheDocument();
});
it("tells staff why the stored template is not the one being sent", async () => {
  request.mockImplementation((url: string) => url.endsWith("/preview") ? Promise.resolve({ subject: "Ready", text_body: "Hello", html_body: "" }) : Promise.resolve({ ...detail, is_overridden: true, problem: "Invalid block tag: lorem." }));
  open();
  expect(await screen.findByText(/Invalid block tag: lorem\./)).toBeVisible();
  expect(screen.getByText("Built-in text is sent")).toBeVisible();
});

it("a save that ends after another machine type was opened leaves that type's text alone (screens-04-r4 F2)", async () => {
  const types = [{ id: 1, name: "Laser", is_active: true, is_overridden: true }, { id: 2, name: "Printer", is_active: true, is_overridden: true }];
  const text = (name: string) => ({ ...detail, subject: `${name} subject`, text_body: `${name} text`, html_body: "" });
  let answer!: (value: unknown) => void;
  request.mockImplementation((url: string, init?: RequestInit) => url.endsWith("/preview") ? Promise.resolve({ subject: "", text_body: "", html_body: "" })
    : init?.method === "PATCH" && url.endsWith("/types/1") ? new Promise(resolve => { answer = resolve; })
    : Promise.resolve(text(url.endsWith("/types/1") ? "Laser" : "Printer")));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const editor = (index: number) => <QueryClientProvider client={client}><MemoryRouter>
    <EmailTemplateEditor makerspaceId={7} selected={{ stream: "machines", audience: "members", key: "accepted", machineType: types[index], canEditSpaceDefault: true, overridableTypes: types }} onSelectMachineType={() => {}} />
  </MemoryRouter></QueryClientProvider>;
  const view = render(editor(0));
  await waitFor(() => expect(screen.getByRole("textbox", { name: "Subject" })).toHaveValue("Laser subject"));
  fireEvent.change(screen.getByRole("textbox", { name: "Subject" }), { target: { value: "Laser new" } });
  fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]);
  await waitFor(() => expect(answer).toBeDefined());

  view.rerender(editor(1));
  await waitFor(() => expect(screen.getByRole("textbox", { name: "Subject" })).toHaveValue("Printer subject"));
  fireEvent.change(screen.getByRole("textbox", { name: "Plain text body" }), { target: { value: "Printer new" } });
  await act(async () => { answer({ ...text("Laser"), subject: "Laser new" }); });
  expect(screen.getByRole("textbox", { name: "Subject" })).toHaveValue("Printer subject");
  expect(screen.getByRole("textbox", { name: "Plain text body" })).toHaveValue("Printer new");
  fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]);
  const patches = () => request.mock.calls.filter(([, init]) => init?.method === "PATCH");
  await waitFor(() => expect(patches()).toHaveLength(2));
  expect(patches()[1][0]).toMatch(/\/types\/2$/);
  expect(JSON.parse(patches()[1][1].body)).toEqual({ text_body: "Printer new" });
});
