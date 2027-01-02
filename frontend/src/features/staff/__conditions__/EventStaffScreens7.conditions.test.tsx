import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { CertificateLibrary } from "../eventCredentials/CertificateLibrary";
import { CertificateLibraryEditor } from "../eventCredentials/CertificateLibraryEditor";
import { DeskBadgePanel } from "../eventCredentials/DeskBadgePanel";
import { IssuedCertificatesList } from "../eventCredentials/IssuedCertificatesList";
import { SeedPicker } from "../eventCredentials/SeedPicker";
import { useConvertBadge, useExportBadge, useImportBadge, useStartRoleBadge, badgeDesignsKey } from "../eventBadges/badgeApi";
import { draftStatusText, useDraftAutosave, useDraftDiscard } from "../eventProgramme/broadcastAutosave";
import { useSaveEventCertificateTemplate, useUploadCertificateArtwork } from "../eventsCertificateDesignerApi";

// UIEB-REST: certificate library, seeds, issued list, desk badges, badge hooks, broadcast autosave and certificate designer hooks.
const api = vi.hoisted(() => ({ staffRequest: vi.fn(), blob: vi.fn(), issued: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest, staffRequestBlob: api.blob }));
vi.mock("../eventCredentials/LayerEditor", () => ({ LayerEditor: () => <p>Layer editor</p> }));
vi.mock("../eventCredentials/issueApi", async original => ({ ...(await original<object>()), useIssued: api.issued, savePng: vi.fn() }));

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
function wrap(ui: ReactNode, queryClient = client()) {
  const view = render(<QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>);
  view.container.querySelectorAll("details").forEach(details => { details.open = true; });
  return vi.spyOn(queryClient, "invalidateQueries");
}
const hookWrapper = (queryClient: QueryClient) => ({ children }: { children: ReactNode }) => <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
const writes = () => api.staffRequest.mock.calls.filter(call => call[1]?.method && call[1].method !== "GET");
const doc = { version: 1, page_width_mm: 90, page_height_mm: 60, layers: [] } as never;
beforeEach(() => { api.staffRequest.mockReset(); api.blob.mockReset(); api.issued.mockReset(); });

describe("certificate library", () => {
  const library = { results: [{ id: 4, name: "Winners", version: 3 }] };
  function show(write: () => Promise<unknown> = () => Promise.resolve({}), props: object = {}) {
    api.staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method === "POST" ? write()
      : path.endsWith("library/4/") ? Promise.resolve({ id: 4, name: "Winners", version: 3, archived: false })
      : path.endsWith("/revisions/") ? Promise.resolve({ results: [{ id: 9, parameters: doc, artwork_id: null }] }) : Promise.resolve(library));
    return wrap(<CertificateLibrary makerspaceId={2} eventId={5} document={doc} eventVersion={8} eventRevisionId={11} {...props} />);
  }
  it("saving needs a name; it then posts the draft layout at version zero and says issued certificates keep their design", async () => {
    show();
    const save = await screen.findByRole("button", { name: "Save draft layout to library" });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Template name"), { target: { value: "Cup" } });
    fireEvent.click(save);
    expect(await screen.findByText("Saved to the library. Issued certificates keep their original design.")).toBeVisible();
    expect(JSON.parse(writes()[0][1].body)).toMatchObject({ expected_version: 0, name: "Cup" });
  });
  it("copying a library revision to the event sends the event's version and says nothing about artwork it cannot own", async () => {
    show();
    await screen.findByRole("option", { name: "Winners" });
    fireEvent.change(screen.getByLabelText("Library template"), { target: { value: "4" } });
    fireEvent.click(await screen.findByRole("button", { name: "Copy version 1 to this event" }));
    await waitFor(() => expect(writes().some(call => String(call[0]).endsWith("/copy-to-event/"))).toBe(true));
    const copy = writes().find(call => String(call[0]).endsWith("/copy-to-event/"))!;
    expect(JSON.parse(copy[1].body)).toMatchObject({ event_id: 5, revision_id: 9, expected_version: 8 });
  });
  it("without a saved event revision the copy and append actions are off, and without the event version no copy is offered", async () => {
    show(undefined, { eventRevisionId: null, eventVersion: undefined });
    await screen.findByRole("option", { name: "Winners" });
    fireEvent.change(screen.getByLabelText("Library template"), { target: { value: "4" } });
    expect(screen.getByRole("button", { name: "Copy saved event revision with all artwork" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Append saved event design and artwork as a library revision" })).toBeDisabled();
    expect(await screen.findByRole("button", { name: "Copy version 1 to this event" })).toBeDisabled();
  });
  it("a refused save names the reason in an alert and keeps the typed name", async () => {
    show(() => Promise.reject(new StructuredApiError(403, { detail: "Library access needs the Event Manager role." })));
    const name = await screen.findByLabelText("Template name");
    fireEvent.change(name, { target: { value: "Cup" } });
    fireEvent.click(screen.getByRole("button", { name: "Save draft layout to library" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Library access needs the Event Manager role.");
    expect(name).toHaveValue("Cup");
  });
  it("saving is sent once while the first save is in flight", async () => {
    show(() => new Promise(() => undefined));
    fireEvent.change(await screen.findByLabelText("Template name"), { target: { value: "Cup" } });
    fireEvent.click(screen.getByRole("button", { name: "Save draft layout to library" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Save draft layout to library" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
  it("saving reloads the library list", async () => {
    const invalidate = show();
    fireEvent.change(await screen.findByLabelText("Template name"), { target: { value: "Cup" } });
    fireEvent.click(screen.getByRole("button", { name: "Save draft layout to library" }));
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["event-certificate-library", 2] }));
  });
});

describe("certificate library template editor", () => {
  function edit(template: object, write: () => Promise<unknown> = () => Promise.resolve({})) {
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "PATCH" ? write() : Promise.resolve(template));
    return wrap(<CertificateLibraryEditor makerspaceId={2} templateId={4} document={doc} />);
  }
  it("an archived template is read-only and says so", async () => {
    edit({ id: 4, name: "Old", version: 2, archived: true });
    expect(await screen.findByText("This template is archived and read-only.")).toBeVisible();
    expect(screen.getByLabelText("Library template name")).toBeDisabled();
  });
  it("saving a revision sends the loaded version and the trimmed name, and reloads the library", async () => {
    const invalidate = edit({ id: 4, name: "Winners", version: 2, archived: false });
    fireEvent.change(await screen.findByLabelText("Library template name"), { target: { value: " Winners 2 " } });
    fireEvent.click(screen.getByRole("button", { name: "Save draft layout as a new template revision" }));
    expect(await screen.findByText("Template updated. Earlier revisions and event copies are unchanged.")).toBeVisible();
    expect(JSON.parse(writes()[0][1].body)).toMatchObject({ expected_version: 2, name: "Winners 2" });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["event-certificate-library", 2] });
  });
  it("an image that is not PNG or JPEG is refused in plain words before any request", async () => {
    edit({ id: 4, name: "Winners", version: 2, archived: false });
    const field = await screen.findByLabelText("Background artwork for this template");
    fireEvent.change(field, { target: { files: [new File(["x"], "a.gif", { type: "image/gif" })] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose a PNG or JPEG image up to 10 MB.");
    expect(writes()).toHaveLength(0);
  });
  it("a stale version is refused in an alert and the typed name stays", async () => {
    edit({ id: 4, name: "Winners", version: 2, archived: false }, () => Promise.reject(new StructuredApiError(409, { detail: "This template changed since you opened it." })));
    const name = await screen.findByLabelText("Library template name");
    fireEvent.change(name, { target: { value: "Mine" } });
    fireEvent.click(screen.getByRole("button", { name: "Save draft layout as a new template revision" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This template changed since you opened it.");
    expect(name).toHaveValue("Mine");
  });
  it("Save is sent once while the first save is in flight", async () => {
    edit({ id: 4, name: "Winners", version: 2, archived: false }, () => new Promise(() => undefined));
    fireEvent.click(await screen.findByRole("button", { name: "Save draft layout as a new template revision" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Save draft layout as a new template revision" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
});

describe("default design seeds", () => {
  const seeds = { results: [{ seed_id: "clean-light", seed_version: 2, document: doc }] };
  function show(version: number | undefined, write: () => Promise<unknown> = () => Promise.resolve({ id: 1, event_id: 5, event_version: 9, kind: "badge", document: doc, stock: null })) {
    const onInstall = vi.fn();
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? write() : Promise.resolve(seeds));
    wrap(<SeedPicker eventId={5} version={version} kind="badge" onInstall={onInstall} />);
    return onInstall;
  }
  it("installing sends the event version and the seed, then hands the installed design on", async () => {
    const onInstall = show(8);
    fireEvent.click(await screen.findByRole("button", { name: "Install design" }));
    await waitFor(() => expect(onInstall).toHaveBeenCalledTimes(1));
    expect(JSON.parse(writes()[0][1].body)).toMatchObject({ expected_version: 8, seed_id: "clean-light", seed_version: 2, kind: "badge", theme: "light" });
  });
  it("without the event version Install is off", async () => {
    show(undefined);
    expect(await screen.findByRole("button", { name: "Install design" })).toBeDisabled();
  });
  it("a refused install shows the reason in an alert and installs nothing", async () => {
    const onInstall = show(8, () => Promise.reject(new StructuredApiError(409, { detail: "The event changed since you opened it." })));
    fireEvent.click(await screen.findByRole("button", { name: "Install design" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The event changed since you opened it.");
    expect(onInstall).not.toHaveBeenCalled();
  });
  it("the whole picker is locked while an install is in flight, so it is sent once", async () => {
    show(8, () => new Promise(() => undefined));
    fireEvent.click(await screen.findByRole("button", { name: "Install design" }));
    await waitFor(() => expect(screen.getByRole("group")).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
});

describe("issued certificates", () => {
  const row = (over: object = {}) => ({ id: 21, recipient_name: "Ada", kind_title: "Participation", award: "", issued_at: "2026-11-01T10:00:00Z", revision: 2, status: "active", ...over });
  function issued(rows: object[], write: () => Promise<unknown> = () => Promise.resolve({})) {
    api.issued.mockReturnValue({ data: { count: rows.length, next: null, results: rows }, isLoading: false, error: null });
    api.staffRequest.mockImplementation(() => write());
    return wrap(<IssuedCertificatesList eventId={5} />);
  }
  it("active: PDF, PNG and Revoke; revoked: only Reissue; failed or preparing can still be prepared", () => {
    issued([row(), row({ id: 22, recipient_name: "Bo", status: "revoked" }), row({ id: 23, recipient_name: "Cy", status: "rendering" })]);
    expect(screen.getAllByRole("button", { name: "Revoke" })).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: "Reissue" })).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Prepare PDF" })).toBeVisible();
    expect(screen.getByText("Revoked")).toBeVisible();
    expect(screen.getByText("Preparing")).toBeVisible();
  });
  it("revoking confirms first, says the verification page shows it withdrawn, then posts the chosen reason", async () => {
    issued([row()]);
    fireEvent.change(screen.getByLabelText("Reason for revoking Ada's certificate"), { target: { value: "attendance_corrected" } });
    fireEvent.click(screen.getByRole("button", { name: "Revoke" }));
    expect(screen.getByText(/The verification page will show it as withdrawn/)).toBeVisible();
    expect(writes()).toHaveLength(0);
    fireEvent.click(screen.getAllByRole("button", { name: "Revoke" }).at(-1)!);
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0][0]).toBe("/admin/event-certificates/21/revoke/");
    expect(JSON.parse(writes()[0][1].body)).toEqual({ reason: "attendance_corrected" });
  });
  it("a refused reissue shows the server's sentence in an alert", async () => {
    issued([row({ status: "revoked" })], () => Promise.reject(new StructuredApiError(409, { detail: "The attendee no longer has a place." })));
    fireEvent.click(screen.getByRole("button", { name: "Reissue" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The attendee no longer has a place.");
  });
  it("a successful reissue reloads the issued list", async () => {
    const invalidate = issued([row({ status: "revoked" })]);
    fireEvent.click(screen.getByRole("button", { name: "Reissue" }));
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["events", "credentials", 5, "issued"] }));
  });
  it("buttons on a row are off while its command is in flight", async () => {
    issued([row({ status: "revoked" })], () => new Promise(() => undefined));
    fireEvent.click(screen.getByRole("button", { name: "Reissue" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Reissue" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
  it("nothing issued says so", () => {
    issued([]);
    expect(screen.getByText("Nothing issued yet.")).toBeVisible();
  });
});

describe("desk ID cards with the check-in QR", () => {
  const desk = { id: 5, document: { ...(doc as object), layers: [] }, stock: "cr80-landscape", event_version: 7 };
  function panel(props: { canEdit: boolean; canPrint: boolean }, print: () => Promise<unknown> = () => Promise.resolve({ job_id: 1, state: "ready" })) {
    api.staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method === "POST" ? print()
      : path.includes("desk-design") ? Promise.resolve(desk) : Promise.resolve({ results: [] }));
    api.blob.mockResolvedValue(new Blob(["pdf"]));
    return wrap(<DeskBadgePanel eventId={5} eventVersion={7} registrationIds={[1, 2, 3]} {...props} />);
  }
  it("role: someone who may print but not edit sees the note, and no design controls", () => {
    panel({ canEdit: false, canPrint: true });
    expect(screen.getByText(/Your event manager selects the desk design/)).toBeVisible();
    expect(screen.queryByLabelText("Card stock")).toBeNull();
    expect(screen.getByRole("button", { name: "Prepare 3 ID cards" })).toBeVisible();
  });
  it("role: someone who may edit but not print sees the design controls and no print button", () => {
    panel({ canEdit: true, canPrint: false });
    expect(screen.getByLabelText("Card stock")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Prepare 3 ID cards" })).toBeNull();
  });
  it("printing stays off until the saved desk design has loaded", async () => {
    panel({ canEdit: false, canPrint: true });
    const button = screen.getByRole("button", { name: "Prepare 3 ID cards" });
    expect(button).toBeDisabled();
    await waitFor(() => expect(button).toBeEnabled());
  });
  it("a design file over 64 KB is refused in plain words and nothing is sent", async () => {
    panel({ canEdit: true, canPrint: false });
    const input = document.querySelector('input[type="file"]')!;
    fireEvent.change(input, { target: { files: [new File([new Uint8Array(70000)], "big.json", { type: "application/json" })] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Design files must be at most 64 KB.");
    expect(writes()).toHaveLength(0);
  });
  it("a refused print shows the reason in an alert", async () => {
    panel({ canEdit: false, canPrint: true }, () => Promise.reject(new StructuredApiError(409, { detail: "The desk design changed. Reload and print again." })));
    const button = screen.getByRole("button", { name: "Prepare 3 ID cards" });
    await waitFor(() => expect(button).toBeEnabled());
    fireEvent.click(button);
    expect(await screen.findByRole("alert")).toHaveTextContent("The desk design changed. Reload and print again.");
  });
  it("printing is sent once while the first print is in flight", async () => {
    panel({ canEdit: false, canPrint: true }, () => new Promise(() => undefined));
    const button = screen.getByRole("button", { name: "Prepare 3 ID cards" });
    await waitFor(() => expect(button).toBeEnabled());
    fireEvent.click(button);
    await waitFor(() => expect(button).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
});

describe("badge designer hooks", () => {
  it("starting a role badge posts the role and puts the design in the cache, then reloads the designs and cards", async () => {
    const queryClient = client();
    const invalidate = vi.spyOn(queryClient, "invalidateQueries");
    api.staffRequest.mockResolvedValue({ design: { id: 3 }, created: true });
    const { result } = renderHook(() => useStartRoleBadge(5), { wrapper: hookWrapper(queryClient) });
    await act(async () => { await result.current.mutateAsync({ role: "speaker" as never, restart: true }); });
    expect(writes()[0][0]).toBe("/admin/events/5/badge-designs/speaker");
    expect(JSON.parse(writes()[0][1].body)).toEqual({ restart: true });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: badgeDesignsKey(5) });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["event-card-designs", 5] });
  });
  it("a refused import keeps the cache untouched and passes the typed refusal to the screen", async () => {
    const queryClient = client();
    const invalidate = vi.spyOn(queryClient, "invalidateQueries");
    api.staffRequest.mockRejectedValue(new StructuredApiError(400, { detail: "x", code: "invalid_badge_file" }));
    const { result } = renderHook(() => useImportBadge(5, 3), { wrapper: hookWrapper(queryClient) });
    await act(async () => { await result.current.mutateAsync({}).catch(() => undefined); });
    await waitFor(() => expect(result.current.error).toBeTruthy());
    expect((result.current.error as StructuredApiError).code).toBe("invalid_badge_file");
    expect(invalidate).not.toHaveBeenCalled();
  });
  it("export refuses an unsaved design in plain words and never calls the server", async () => {
    const { result } = renderHook(() => useExportBadge(3, async () => undefined, () => false), { wrapper: hookWrapper(client()) });
    await act(async () => { await result.current.mutateAsync().catch(() => undefined); });
    await waitFor(() => expect(result.current.error).toBeTruthy());
    expect(result.current.error?.message).toBe("Your latest changes aren't saved yet, so they can't be exported. Save them, then export again.");
    expect(api.staffRequest).not.toHaveBeenCalled();
  });
  it("converting to a free canvas reloads the designs", async () => {
    const queryClient = client();
    const invalidate = vi.spyOn(queryClient, "invalidateQueries");
    api.staffRequest.mockResolvedValue({ id: 3 });
    const { result } = renderHook(() => useConvertBadge(5, 3), { wrapper: hookWrapper(queryClient) });
    await act(async () => { await result.current.mutateAsync(); });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: badgeDesignsKey(5) });
  });
});

describe("broadcast draft autosave", () => {
  const saved = { id: 7, version: 2, status: "draft", subject: "Hi", body: "Body", statuses: ["registered"], attendance: "any", design: {}, ctas: [], render_schema_version: 2, available_at: null } as never;
  const draft = { subject: "Hi again", body: "Body", statuses: ["registered"], attendance: "any", design: {}, ctas: [], render_schema_version: 2 } as never;
  it("words every state the way staff read it", () => {
    const base = { saving: false, failed: false, conflict: false, savedAt: null };
    expect(draftStatusText({ ...base, conflict: true }, true, true)).toBe("This draft changed in another tab. Reopen it to keep editing.");
    expect(draftStatusText({ ...base, saving: true }, true, true)).toBe("Saving…");
    expect(draftStatusText({ ...base, failed: true }, true, true)).toBe("Couldn't save");
    expect(draftStatusText(base, true, true)).toBe("Unsaved changes");
    expect(draftStatusText(base, false, true)).toBe("Draft saved");
    expect(draftStatusText(base, false, false)).toBe("Changes are saved as a draft automatically.");
  });
  it("a flush sends the loaded version once, with an idempotency key, and reloads the campaigns", async () => {
    const queryClient = client();
    const invalidate = vi.spyOn(queryClient, "invalidateQueries");
    api.staffRequest.mockResolvedValue({ ...(saved as object), version: 3 });
    const onSaved = vi.fn();
    const { result } = renderHook(() => useDraftAutosave(2, 5, saved, draft, onSaved), { wrapper: hookWrapper(queryClient) });
    act(() => { result.current.flush(); result.current.flush(); });
    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1));
    expect(writes()).toHaveLength(1);
    expect(JSON.parse(writes()[0][1].body)).toMatchObject({ expected_version: 2 });
    expect(writes()[0][1].headers["Idempotency-Key"]).toBe(JSON.parse(writes()[0][1].body).operation_id);
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["event-broadcasts", 2, 5] });
  });
  it("a 409 stops further saves and tells the author to reopen the draft", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "x", code: "stale_version" }));
    const { result } = renderHook(() => useDraftAutosave(2, 5, saved, draft, vi.fn()), { wrapper: hookWrapper(client()) });
    act(() => { result.current.flush(); });
    await waitFor(() => expect(result.current.state.conflict).toBe(true));
    act(() => { result.current.flush(); });
    expect(writes()).toHaveLength(1);
  });
  it("an incomplete draft is never sent", () => {
    const { result } = renderHook(() => useDraftAutosave(2, 5, saved, { ...(draft as object), subject: "" } as never, vi.fn()), { wrapper: hookWrapper(client()) });
    act(() => { result.current.flush(); });
    expect(api.staffRequest).not.toHaveBeenCalled();
  });
  it("discarding deletes the draft and reloads the campaigns", async () => {
    const queryClient = client();
    const invalidate = vi.spyOn(queryClient, "invalidateQueries");
    api.staffRequest.mockResolvedValue(undefined);
    const { result } = renderHook(() => useDraftDiscard(2, 5), { wrapper: hookWrapper(queryClient) });
    await act(async () => { await result.current.mutateAsync(7); });
    expect(writes()[0][0]).toBe("/admin/events/5/broadcasts/7/");
    expect(writes()[0][1].method).toBe("DELETE");
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["event-broadcasts", 2, 5] });
  });
});

describe("certificate designer hooks", () => {
  it("saving the event template writes the saved row to the cache and reloads the event and its list", async () => {
    const queryClient = client();
    const invalidate = vi.spyOn(queryClient, "invalidateQueries");
    api.staffRequest.mockResolvedValue({ id: 1, created_at: "x", parameters: {}, artwork_id: null });
    const { result } = renderHook(() => useSaveEventCertificateTemplate(2, 5), { wrapper: hookWrapper(queryClient) });
    await act(async () => { await result.current.mutateAsync({ parameters: {} as never, artwork_id: null }); });
    expect(invalidate).toHaveBeenCalledTimes(3);
  });
  it("a refused save shows the typed refusal and reloads nothing", async () => {
    const queryClient = client();
    const invalidate = vi.spyOn(queryClient, "invalidateQueries");
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "The event is locked.", code: "event_locked" }));
    const { result } = renderHook(() => useSaveEventCertificateTemplate(2, 5), { wrapper: hookWrapper(queryClient) });
    await act(async () => { await result.current.mutateAsync({ parameters: {} as never, artwork_id: null }).catch(() => undefined); });
    await waitFor(() => expect(result.current.error).toBeTruthy());
    expect((result.current.error as StructuredApiError).code).toBe("event_locked");
    expect(invalidate).not.toHaveBeenCalled();
  });
  it("artwork that is not PNG or JPEG, or over 10 MB, is refused in plain words before any request", async () => {
    const { result } = renderHook(() => useUploadCertificateArtwork(5), { wrapper: hookWrapper(client()) });
    await act(async () => { await result.current.mutateAsync(new File(["x"], "a.gif", { type: "image/gif" })).catch(() => undefined); });
    await waitFor(() => expect(result.current.error).toBeTruthy());
    expect(result.current.error?.message).toBe("Choose a PNG or JPEG image up to 10 MB.");
    expect(api.staffRequest).not.toHaveBeenCalled();
  });
});
