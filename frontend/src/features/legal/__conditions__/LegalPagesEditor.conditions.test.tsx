import { MemoryRouter } from "react-router-dom";
import { LegalPagesEditor } from "../LegalPagesEditor";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { ReactElement } from "react";
import { apiError } from "../../../lib/api/errors";
import { createQueryClient } from "../../../lib/queryClient";

const { staffRequest, memberRequest, publicV1Request } = vi.hoisted(() => ({
  staffRequest: vi.fn(), memberRequest: vi.fn(), publicV1Request: vi.fn(),
}));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest, memberRequest, publicV1Request }));
beforeEach(() => { staffRequest.mockReset(); memberRequest.mockReset(); publicV1Request.mockReset(); });

function mount(node: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const view = render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return { client, invalidate, ...view };
}


const platform = "/admin/platform/legal-pages/privacy";
const page = (markdown: string, source: string) => ({ slug: "privacy", title: "Privacy policy", markdown, source, language: "", updated_at: null as string | null });
const writes = () => staffRequest.mock.calls.filter(([, init]) => init?.method);
const show = () => mount(<MemoryRouter><LegalPagesEditor scope={{ kind: "platform" }} /></MemoryRouter>);

it("saves legal text once and refreshes both the editor and public privacy query", async () => {
  let finish!: () => void;
  let current = page("Original terms", "platform");
  staffRequest.mockImplementation(async (_path, init) => {
    if (init?.method === "PUT") return new Promise(resolve => {
      finish = () => { current = page("New privacy text", "platform"); resolve(current); };
    });
    return current;
  });
  const { invalidate } = show();
  const editor = await screen.findByRole("textbox");
  await waitFor(() => expect(editor).toHaveValue("Original terms"));
  fireEvent.change(editor, { target: { value: "New privacy text" } });
  fireEvent.click(screen.getByRole("button", { name: "Save page" }));
  const saving = await screen.findByRole("button", { name: "Saving…" });
  expect(saving).toBeDisabled();
  fireEvent.click(saving);
  expect(writes()).toEqual([[platform, { method: "PUT", body: '{"markdown":"New privacy text","expected_updated_at":null,"language":""}' }]]);
  finish();
  expect(await screen.findByText("Saved. Visitors see the new text now.")).toBeVisible();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["legal-page-editor", "platform", 0, "privacy"] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["legal-page", "privacy"] });
});

it("discloses and cancels legal reset before any DELETE", async () => {
  let current = page("Operator privacy", "platform");
  staffRequest.mockImplementation(async (_path, init) => {
    if (init?.method === "DELETE") { current = page("Default privacy", "default"); return; }
    return current;
  });
  const { invalidate } = show();
  const open = await screen.findByRole("button", { name: "Return to the shipped default" });
  fireEvent.click(open);
  const dialog = () => within(screen.getByRole("dialog", { name: "Return to the shipped default?" }));
  expect(dialog().getByText("Your text for this page is removed. Spaces without their own text show the default again.")).toBeVisible();
  fireEvent.click(dialog().getByRole("button", { name: "Cancel" }));
  expect(writes()).toEqual([]);
  fireEvent.click(open);
  fireEvent.click(dialog().getByRole("button", { name: "Use the default" }));
  await waitFor(() => expect(screen.getByRole("textbox")).toHaveValue("Default privacy"));
  expect(writes()).toEqual([[`${platform}?language=`, { method: "DELETE" }]]);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["legal-page", "privacy"] });
});

it("associates a server markdown validation message with the editor", async () => {
  staffRequest.mockImplementation(async (_path, init) => {
    if (init?.method === "PUT") throw apiError(400, { markdown: ["Write the page, or delete it to use the default."] });
    return page("Old policy", "platform");
  });
  const { client } = show();
  const box = await screen.findByRole("textbox");
  await waitFor(() => expect(box).toHaveValue("Old policy"));
  fireEvent.change(box, { target: { value: "New draft" } });
  fireEvent.click(screen.getByRole("button", { name: "Save page" }));
  await waitFor(() => expect(box).toHaveAccessibleDescription("Write the page, or delete it to use the default."));
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 400, code: undefined });
  expect(box).toHaveValue("New draft");
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});

it.each([
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action.", false],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it.", false],
  [404, undefined, "Own privacy and terms pages are switched off for this space.", "Own privacy and terms pages are switched off for this space.", false],
  [503, "unavailable", "Legal pages are unavailable.", "Legal pages are unavailable.", true],
] as const)("shows a legal page load state %s %s and enables Retry only for the outage", async (status, code, detail, copy, retry) => {
  staffRequest.mockRejectedValue(apiError(status, { code, detail }));
  const { client } = mount(<MemoryRouter><LegalPagesEditor scope={{ kind: "space", makerspaceId: 4 }} /></MemoryRouter>);
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getQueryState(["legal-page-editor", "space", 4, "privacy"])?.error).toMatchObject({ status, code });
  expect(screen.getByRole("textbox")).toBeDisabled();
  if (retry) expect(screen.getByRole("button", { name: "Retry" })).toBeEnabled();
  else expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(writes()).toEqual([]);
});

it("confirms before clearing a space override and keeps the public page on the platform text", async () => {
  const path = "/admin/makerspace/4/legal-pages/privacy";
  let current = page("Space privacy", "space");
  staffRequest.mockImplementation(async (_path, init) => {
    if (init?.method === "PUT") current = page("Platform privacy", "platform");
    return current;
  });
  const { invalidate } = mount(<MemoryRouter><LegalPagesEditor scope={{ kind: "space", makerspaceId: 4 }} /></MemoryRouter>);
  const textbox = await screen.findByRole("textbox");
  await waitFor(() => expect(textbox).toHaveValue("Space privacy"));
  fireEvent.change(textbox, { target: { value: "" } });
  const save = () => screen.getByRole("button", { name: "Save page" });
  fireEvent.click(save());
  const dialog = () => within(screen.getByRole("dialog", { name: "Use the platform's text?" }));
  expect(dialog().getByText("This removes the space's saved text. Visitors will see the platform's text.")).toBeVisible();
  fireEvent.click(dialog().getByRole("button", { name: "Cancel" }));
  expect(writes()).toEqual([]);
  fireEvent.click(save());
  fireEvent.click(dialog().getByRole("button", { name: "Use platform text" }));
  await waitFor(() => expect(textbox).toHaveAttribute("placeholder", "Platform privacy"));
  expect(writes()).toEqual([[path, { method: "PUT", body: '{"markdown":"","expected_updated_at":null}' }]]);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["legal-page", "privacy"] });
});

it("clears an unsaved draft when switching between spaces with identical saved text", async () => {
  staffRequest.mockResolvedValue(page("Shared policy", "space"));
  const view = (makerspaceId: number) => <MemoryRouter><LegalPagesEditor scope={{ kind: "space", makerspaceId }} /></MemoryRouter>;
  const { client, rerender } = mount(view(4));
  await waitFor(() => expect(screen.getByRole("textbox")).toHaveValue("Shared policy"));
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "Draft for space four" } });
  rerender(<QueryClientProvider client={client}>{view(5)}</QueryClientProvider>);
  await waitFor(() => expect(screen.getByRole("textbox")).toHaveValue("Shared policy"));
  expect(screen.getByRole("button", { name: "Save page" })).toBeDisabled();
  expect(writes()).toEqual([]);
});

it("asks before switching page throws away unsaved text (screens-07 X1)", async () => {
  staffRequest.mockResolvedValue(page("Original terms", "platform"));
  show();
  const editor = await screen.findByRole("textbox");
  await waitFor(() => expect(editor).toHaveValue("Original terms"));
  fireEvent.change(editor, { target: { value: "Half written" } });
  const other = screen.getAllByRole("radio").find(node => !(node as HTMLInputElement).checked && node.getAttribute("aria-checked") !== "true")!;
  fireEvent.click(other);
  fireEvent.click(within(await screen.findByRole("dialog", { name: "Leave without saving?" })).getByRole("button", { name: "Keep editing" }));
  expect(screen.getByRole("textbox")).toHaveValue("Half written");
});

it("keeps typed text when the same page is read again (screens-07 X2)", async () => {
  staffRequest.mockResolvedValue(page("Original terms", "platform"));
  const { client } = show();
  const editor = await screen.findByRole("textbox");
  await waitFor(() => expect(editor).toHaveValue("Original terms"));
  fireEvent.change(editor, { target: { value: "Half written" } });
  staffRequest.mockResolvedValue(page("Changed elsewhere", "platform"));
  await client.refetchQueries();
  expect(screen.getByRole("textbox")).toHaveValue("Half written");
});

it("refuses a stale save, keeps the typed text, and saves over the newer text only when asked again (screens-04-r4 F5)", async () => {
  let current = { ...page("Original terms", "platform"), updated_at: "2026-12-01T10:00:00Z" };
  staffRequest.mockImplementation(async (_path, init) => {
    if (init?.method !== "PUT") return current;
    const sent = JSON.parse(init.body);
    if (sent.expected_updated_at !== current.updated_at) throw apiError(409, { code: "stale_version", detail: "Someone changed this page." });
    current = { ...page(sent.markdown, "platform"), updated_at: "2026-12-03T10:00:00Z" };
    return current;
  });
  const client = createQueryClient();
  render(<QueryClientProvider client={client}><MemoryRouter><LegalPagesEditor scope={{ kind: "platform" }} /></MemoryRouter></QueryClientProvider>);
  const editor = await screen.findByRole("textbox");
  await waitFor(() => expect(editor).toHaveValue("Original terms"));
  fireEvent.change(editor, { target: { value: "My terms" } });
  current = { ...page("A colleague's terms", "platform"), updated_at: "2026-12-02T10:00:00Z" };
  fireEvent.click(screen.getByRole("button", { name: "Save page" }));
  expect(await screen.findByText(/^This changed elsewhere while you were editing/)).toBeVisible();
  expect(screen.getByText(/^Someone changed this while you were editing/)).toBeVisible();
  expect(editor).toHaveValue("My terms");
  expect(current.markdown).toBe("A colleague's terms");
  fireEvent.click(screen.getByRole("button", { name: "Save page" }));
  await waitFor(() => expect(current.markdown).toBe("My terms"));
  expect(writes().map(([, init]) => JSON.parse(init.body).expected_updated_at)).toEqual(["2026-12-01T10:00:00Z", "2026-12-02T10:00:00Z"]);
});

it("tells the operator that the start page has no imprint while there is no text (persona-fx-setup-r3 F7)", async () => {
  let text = "";
  staffRequest.mockImplementation(async (path, init) => {
    if (init?.method === "PUT") text = JSON.parse(init.body).markdown;
    return path.endsWith("/imprint") ? { ...page(text, text ? "platform" : "default"), slug: "imprint" } : page("Privacy", "platform");
  });
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><LegalPagesEditor scope={{ kind: "platform" }} /></MemoryRouter></QueryClientProvider>);
  const note = "Visitors see no imprint on the start page until you write one.";
  await waitFor(() => expect(screen.getByRole("textbox")).toHaveValue("Privacy"));
  expect(screen.queryByText(note)).toBeNull();
  fireEvent.click(screen.getByRole("radio", { name: "Imprint" }));
  expect(await screen.findByText(note)).toBeVisible();
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "# Host" } });
  fireEvent.click(screen.getByRole("button", { name: "Save page" }));
  await waitFor(() => expect(screen.queryByText(note)).toBeNull());
});

it("returns to the default only over the text that was shown, and saves the language that was shown (screens-04-r5 F2)", async () => {
  let current: ReturnType<typeof page> = { ...page("Morning terms", "platform"), language: "de", updated_at: "2026-12-01T10:00:00Z" };
  staffRequest.mockImplementation(async (path, init) => {
    if (init?.method === "PUT") return current;
    if (init?.method !== "DELETE") return current;
    const sent = new URLSearchParams(path.split("?")[1]);
    if (sent.get("language") !== "de" || sent.get("expected_updated_at") !== current.updated_at) {
      throw apiError(409, { code: "stale_version", detail: "Someone changed this page." });
    }
    current = page("Shipped", "default");
  });
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><LegalPagesEditor scope={{ kind: "platform" }} /></MemoryRouter></QueryClientProvider>);
  await waitFor(() => expect(screen.getByRole("textbox")).toHaveValue("Morning terms"));
  current = { ...current, markdown: "Noon terms", updated_at: "2026-12-01T12:00:00Z" };
  const open = () => fireEvent.click(screen.getByRole("button", { name: "Return to the shipped default" }));
  const dialog = () => within(screen.getByRole("dialog", { name: "Return to the shipped default?" }));
  open();
  for (const attempt of [1, 2]) { // asked again in the same dialog: the newer text is still behind it, unread
    fireEvent.click(dialog().getByRole("button", { name: "Use the default" }));
    await waitFor(() => expect(writes()).toHaveLength(attempt));
    expect(await dialog().findByRole("alert")).toBeVisible();
    await waitFor(() => expect(dialog().getByRole("button", { name: "Use the default" })).toBeEnabled());
  }
  expect(current.markdown).toBe("Noon terms");
  fireEvent.click(dialog().getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.getByRole("textbox")).toHaveValue("Noon terms"));
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "Mine" } });
  fireEvent.click(screen.getByRole("button", { name: "Save page" }));
  await waitFor(() => expect(writes()).toHaveLength(3));
  expect(JSON.parse(writes()[2][1].body)).toEqual({ markdown: "Mine", expected_updated_at: "2026-12-01T12:00:00Z", language: "de" });
  await waitFor(() => expect(screen.getByRole("textbox")).toHaveValue("Noon terms"));
  open();
  fireEvent.click(dialog().getByRole("button", { name: "Use the default" }));
  await waitFor(() => expect(screen.getByRole("textbox")).toHaveValue("Shipped"));
});
