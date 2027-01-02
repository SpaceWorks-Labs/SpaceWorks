import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import type { CardDesign, CardDocument } from "./cardTypes";
import { doc, layer } from "./designerFixtures.test";
import { designKey, saveDesign } from "./designerApi";
import { writeDeviceDraft } from "./deviceDraft";
import { useCardDesign } from "./useCardDesign";
import { useDesignerEditing } from "./useDesignerEditing";

vi.mock("./designerApi", () => ({
  designKey: (id: number) => ["card-design", id],
  saveDesign: vi.fn(),
}));

const initial: CardDesign = {
  id: 72, domain: "member_cards", name: "Default", plan_id: null, title_id: null, programme_id: null,
  organization_id: null, event_id: null, ticket_type_id: null, target_label: "Space default", status: "draft",
  document: doc([layer({ id: "art", x_mm: 0 })]), revision: 4, published_revision: null, published_at: null,
  has_unpublished_changes: true, pending_approval: null, last_review: null, needs_approval: false,
  can_approve: false, can_edit: true, paused_reason: null, updated_at: "2026-12-03T00:00:00.000Z",
};
const draftKey = `sw:card-design-draft:${initial.id}`;
const save = vi.mocked(saveDesign);

function moved(document: CardDocument, x: number): CardDocument {
  return { ...document, front: { ...document.front, layers: [{ ...document.front.layers[0], x_mm: x }] } };
}

function setup(design = initial) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const hook = renderHook((current: CardDesign) => useCardDesign(current, true), { initialProps: design, wrapper });
  const edit = (x: number) => act(() => hook.result.current.update((document) => moved(document, x)));
  const flush = async () => {
    let saved: boolean | undefined;
    await act(async () => { saved = await hook.result.current.flush(); });
    return saved;
  };
  return { ...hook, edit, client, flush };
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(initial.updated_at));
  save.mockReset();
  window.localStorage.removeItem(draftKey);
});
afterEach(() => {
  vi.clearAllTimers();
  vi.useRealTimers();
  window.localStorage.removeItem(draftKey);
});

describe("card design history", () => {
  it("keeps exactly 50 undos after 51 document records", () => {
    const { result, edit } = setup();
    for (let x = 1; x <= 51; x += 1) edit(x);
    for (let x = 50; x >= 1; x -= 1) {
      expect(result.current.canUndo).toBe(true);
      act(() => result.current.undo());
      expect(result.current.document.front.layers[0].x_mm).toBe(x);
    }
    expect(result.current.canUndo).toBe(false);
    expect(result.current.canRedo).toBe(true);
    act(() => result.current.undo());
    expect(result.current.document.front.layers[0].x_mm).toBe(1);
  });

  it("a refused add at 60 leaves selection, history, document and autosave untouched", async () => {
    const full = doc(Array.from({ length: 60 }, (_, index) => layer({ id: `layer-${index}` })));
    const client = new QueryClient({ defaultOptions: { queries: { gcTime: Infinity } } });
    const setSelection = vi.fn();
    const { result } = renderHook(() => {
      const working = useCardDesign({ ...initial, document: full }, true);
      const editing = useDesignerEditing({ update: working.update, sideName: "front", side: working.document.front,
        stock: full.stock, selection: ["layer-0"], setSelection, canEdit: true });
      return { working, editing };
    }, { wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> });
    act(() => result.current.editing.add(layer({ id: "refused" })));
    expect(result.current.working.document).toBe(full);
    expect(result.current.working.canUndo).toBe(false);
    expect(result.current.working.status).toBe("saved");
    expect(setSelection).toHaveBeenCalledTimes(0);
    await act(async () => { await vi.advanceTimersByTimeAsync(900); });
    expect(save).toHaveBeenCalledTimes(0);
  });

  it("reload clears undo, redo and the pending autosave before adopting the server copy", async () => {
    const { result, edit, client } = setup();
    edit(1);
    edit(2);
    act(() => result.current.undo());
    expect([result.current.canUndo, result.current.canRedo, result.current.status]).toEqual([true, true, "pending"]);
    const fresh = { ...initial, revision: 5, document: moved(initial.document, 25) };
    client.setQueryData(designKey(initial.id), fresh);
    await act(async () => { await result.current.reload(); });
    expect(result.current.document).toBe(fresh.document);
    expect(result.current.currentRevision()).toBe(5);
    expect([result.current.canUndo, result.current.canRedo, result.current.status]).toEqual([false, false, "saved"]);
    act(() => { result.current.undo(); result.current.redo(); });
    await act(async () => { await vi.advanceTimersByTimeAsync(900); });
    expect(save).toHaveBeenCalledTimes(0);
  });

  it("clears both history stacks when adopting a newer server revision", async () => {
    const { result, edit, rerender, flush } = setup();
    edit(1);
    edit(2);
    act(() => result.current.undo());
    save.mockResolvedValueOnce({ ...initial, revision: 5, document: result.current.document });
    expect(await flush()).toBe(true);
    expect([result.current.canUndo, result.current.canRedo]).toEqual([true, true]);
    const fresh = { ...initial, revision: 6, document: moved(initial.document, 25) };
    rerender(fresh);
    expect(result.current.document).toBe(fresh.document);
    expect([result.current.canUndo, result.current.canRedo]).toEqual([false, false]);
  });
});

describe("card design saves and device drafts", () => {
  it("returns failure for 409, leaves conflict visible and writes no device draft", async () => {
    const { result, edit, flush } = setup();
    save.mockRejectedValueOnce(new StructuredApiError(409, { code: "card_design_conflict", detail: "Stale revision" }));
    edit(11);
    expect(await flush()).toBe(false);
    await expect(save.mock.results[0].value).rejects.toMatchObject({ status: 409, code: "card_design_conflict" });
    expect(result.current.status).toBe("conflict");
    expect(window.localStorage.getItem(draftKey)).toBeNull();
    expect(await flush()).toBe(false);
    expect(save).toHaveBeenCalledTimes(1);
  });

  it("returns failure for 500 and writes the current revision, then clears the draft on success", async () => {
    const { result, edit, flush } = setup();
    save.mockRejectedValueOnce(new StructuredApiError(500, { code: "server_error", detail: "Save failed" }));
    edit(12);
    expect(await flush()).toBe(false);
    await expect(save.mock.results[0].value).rejects.toMatchObject({ status: 500, code: "server_error" });
    expect(result.current.status).toBe("error");
    expect(JSON.parse(window.localStorage.getItem(draftKey)!)).toEqual({
      revision: 4, savedAt: initial.updated_at, document: result.current.document,
    });
    save.mockResolvedValueOnce({ ...initial, revision: 5, document: result.current.document });
    expect(await flush()).toBe(true);
    expect(result.current.status).toBe("saved");
    expect(window.localStorage.getItem(draftKey)).toBeNull();
  });

  it("restores the device document and records exactly one undo", () => {
    const draft = moved(initial.document, 25);
    writeDeviceDraft(initial.id, initial.revision, draft);
    const { result } = setup();
    act(() => result.current.restoreDeviceDraft());
    expect(result.current.document).toEqual(draft);
    expect(result.current.deviceDraft).toBeNull();
    expect(result.current.canUndo).toBe(true);
    act(() => result.current.undo());
    expect(result.current.document).toBe(initial.document);
    expect(result.current.canUndo).toBe(false);
  });

  it("discard removes the device key without applying the draft", () => {
    writeDeviceDraft(initial.id, initial.revision, moved(initial.document, 25));
    const { result } = setup();
    expect(result.current.deviceDraft?.revision).toBe(4);
    act(() => result.current.discardDeviceDraft());
    expect(window.localStorage.getItem(draftKey)).toBeNull();
    expect(result.current.deviceDraft).toBeNull();
    expect(result.current.document).toBe(initial.document);
    expect(result.current.canUndo).toBe(false);
  });

  it("drops the device draft when the incoming server revision bumps", () => {
    writeDeviceDraft(initial.id, initial.revision, moved(initial.document, 25));
    const { result, rerender } = setup();
    expect(result.current.deviceDraft?.revision).toBe(4);
    rerender({ ...initial, revision: 5 });
    expect(result.current.deviceDraft).toBeNull();
    expect(window.localStorage.getItem(draftKey)).toBeNull();
  });

  it("coalesces overlapping flushes and autosave, with each request using a newer revision", async () => {
    const { result, edit } = setup();
    let finishFirst!: (saved: CardDesign) => void;
    save.mockReturnValueOnce(new Promise((resolve) => { finishFirst = resolve; }));
    edit(11);
    const first = result.current.document;
    await act(async () => { await vi.advanceTimersByTimeAsync(900); });
    edit(12);
    const second = result.current.document;
    save.mockResolvedValueOnce({ ...initial, revision: 6, document: second });
    let flushed!: Promise<boolean[]>;
    await act(async () => {
      flushed = Promise.all([result.current.flush(), result.current.flush()]);
    });
    expect(save.mock.calls).toEqual([[initial.id, first, 4]]);
    await act(async () => {
      finishFirst({ ...initial, revision: 5, document: first });
      expect(await flushed).toEqual([true, true]);
    });
    await act(async () => { await vi.advanceTimersByTimeAsync(900); });
    expect(save.mock.calls).toEqual([[initial.id, first, 4], [initial.id, second, 5]]);
    expect(result.current.currentRevision()).toBe(6);
    expect(result.current.status).toBe("saved");
  });
});
