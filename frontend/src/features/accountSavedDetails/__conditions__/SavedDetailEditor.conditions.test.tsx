import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { SavedDetailEditor } from "../SavedDetailEditor";
import { fields } from "../fieldPresentation";
import { savedDetailsKey, type SavedField } from "../types";
import { isUsable } from "../../../test/controls";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), memberRequest: request,
}));
const initial: SavedField = { field_key: "institution", value: "Saved college", version: 1, sensitive: false, default_save: true };
const presentation = fields.find(field => field.key === "institution")!;
const actorId = 17;
const field = () => screen.getByRole("textbox", { name: "School or college" });
const save = () => screen.getByRole("button", { name: "Save “School or college”" });
const path = "/member/saved-details/institution/";
function mount() {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const ui = (saved: SavedField) => <QueryClientProvider client={client}><SavedDetailEditor actorId={actorId} presentation={presentation} saved={saved} version={saved.version} /></QueryClientProvider>;
  const view = render(ui(initial));
  return { invalidate, reload: (saved: SavedField) => view.rerender(ui(saved)) };
}
function draft() {
  fireEvent.change(field(), { target: { value: "Draft college" } });
}
function assertCommand(method: string, body: object) {
  expect(request).toHaveBeenCalledOnce();
  const [url, options] = request.mock.calls[0];
  const id = options.headers["Idempotency-Key"];
  expect(id).toMatch(/^[a-f0-9-]{36}$/i);
  expect([url, options]).toEqual([path, {
    method, headers: { "Idempotency-Key": id },
    body: JSON.stringify({ operation_id: id, expected_version: 1, ...body }),
  }]);
}
beforeEach(() => request.mockReset());

it("sends a single versioned save and invalidates the owner's saved details", async () => {
  let finish!: (value: object) => void;
  request.mockReturnValueOnce(new Promise<object>(resolve => { finish = resolve; }));
  const { invalidate } = mount();
  draft();
  fireEvent.click(save());
  await waitFor(() => expect(save()).toBeDisabled());
  fireEvent.submit(save().closest("form")!);
  assertCommand("PUT", { value: "Draft college", save_consent: true });
  finish({ field_key: "institution", version: 2, value: "Draft college" });
  expect(await screen.findByText("Saved detail updated.")).toBeVisible();
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: savedDetailsKey(actorId) });
});

it("retains the draft and reloads on a stale saved detail", async () => {
  request.mockRejectedValueOnce(apiError(409, { code: "stale_version", current_version: 2 }));
  const { invalidate, reload } = mount();
  draft();
  fireEvent.click(save());
  expect((await screen.findByRole("alert")).textContent).toBe("Someone changed this while you were editing, so it was not saved. The latest version is loaded now: check it, then save again.");
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: savedDetailsKey(actorId) });
  reload({ ...initial, version: 2, value: "Changed college" });
  expect(field()).toHaveValue("Draft college");
  expect(save()).toHaveAttribute("aria-disabled", "true");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Review current saved value" }));
  expect(field()).toHaveValue("Changed college");
  expect(isUsable(save())).toBe(true);
  expect(request).toHaveBeenCalledOnce();
});

it("cancels deletion without sending and refreshes only after a confirmed delete", async () => {
  request.mockResolvedValueOnce({ field_key: "institution", version: 2 });
  const { invalidate } = mount();
  const remove = () => fireEvent.click(screen.getByRole("button", { name: "Delete “School or college”…" }));
  remove();
  const dialog = screen.getByRole("dialog");
  expect(dialog).toHaveAccessibleDescription("It is removed from your private details. Answers you already submitted to events are not changed.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request).not.toHaveBeenCalled();
  remove();
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete" }));
  expect(await screen.findByText("Saved detail deleted. Submitted event answers follow their event’s retention policy.")).toBeVisible();
  assertCommand("DELETE", {});
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: savedDetailsKey(actorId) });
});

it("shows a refused saved-detail write without refreshing or offering Retry", async () => {
  const detail = "Use an active member account.";
  request.mockRejectedValueOnce(apiError(403, { code: "permission_denied", detail }));
  const { invalidate } = mount();
  draft();
  fireEvent.click(save());
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(field()).toHaveValue("Draft college");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(invalidate).not.toHaveBeenCalled();
});

it("associates an invalid value refusal with the saved field and retains its input", async () => {
  const detail = "Check this saved detail.";
  request.mockRejectedValueOnce(apiError(400, { code: "invalid_field_type", detail }));
  mount();
  draft();
  fireEvent.click(save());
  expect(await screen.findByText(detail)).toBeVisible();
  expect(field()).toHaveAccessibleDescription("Private saved detail. Your sign-in details and public profile stay separate. " + detail);
  expect(field()).toHaveValue("Draft college");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});
