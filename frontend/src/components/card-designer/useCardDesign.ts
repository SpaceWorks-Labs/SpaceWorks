// The working copy of one design: undo/redo (50 whole-document snapshots), autosave
// debounced 900 ms with compare-and-swap, and a conflict state when someone else saved.
import { t } from "@lingui/core/macro";
import { useCallback, useEffect, useEffectEvent, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { StructuredApiError } from "../../lib/api";
import type { CardDesign, CardDocument } from "./cardTypes";
import { designKey, saveDesign } from "./designerApi";
import { useJoinedEdits, type RecordMode } from "./undoHistory";
import { clearDeviceDraft, readDeviceDraft, writeDeviceDraft, type DeviceDraft } from "./deviceDraft";

export type SaveStatus = "saved" | "pending" | "saving" | "error" | "conflict";
export const SAVE_STATUS_LABELS: Record<SaveStatus, string> = {
  saved: t`Saved`, pending: t`Unsaved changes`, saving: t`Saving…`, error: t`Not saved`, conflict: t`Someone else saved`,
};
const HISTORY = 50;
const SAVE_DELAY_MS = 900;

export function useCardDesign(design: CardDesign, canEdit: boolean) {
  const client = useQueryClient();
  const [document, setDocument] = useState<CardDocument>(design.document);
  const [status, setStatus] = useState<SaveStatus>("saved");
  const [error, setError] = useState<string | null>(null);
  const [undoStack, setUndo] = useState<CardDocument[]>([]);
  const [redoStack, setRedo] = useState<CardDocument[]>([]);
  const [storedDraft, setDeviceDraft] = useState<DeviceDraft | null>(() => canEdit ? readDeviceDraft(design.id, design.revision) : null);
  const edits = useJoinedEdits();
  const revision = useRef(design.revision);
  const latest = useRef(design.document);
  const persisted = useRef(design.document);
  const inFlight = useRef<Promise<boolean> | null>(null);
  const queued = useRef(false);
  const conflicted = useRef(false);
  const adoption = useRef(0);
  const timer = useRef<number | null>(null);
  const mounted = useRef(true);

  const clearTimer = useCallback(() => {
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = null;
  }, []);

  const save = useCallback((): Promise<boolean> => {
    clearTimer();
    if (conflicted.current) return Promise.resolve(false);
    if (inFlight.current) {
      queued.current = true;
      return inFlight.current;
    }
    if (!canEdit) return Promise.resolve(true);
    const generation = adoption.current;
    // Schedule the drain after installing its promise so every caller shares one writer.
    inFlight.current = Promise.resolve().then(async () => {
      do {
        queued.current = false;
        if (generation !== adoption.current) return false;
        const snapshot = latest.current;
        if (snapshot === persisted.current) {
          setStatus("saved");
          setError(null);
          return true;
        }
        setStatus("saving");
        try {
          const saved = await saveDesign(design.id, snapshot, revision.current);
          if (generation !== adoption.current) return false;
          const recovery = readDeviceDraft(design.id, revision.current);
          revision.current = saved.revision;
          persisted.current = snapshot;
          client.setQueryData(designKey(design.id), saved);
          if (recovery && latest.current !== snapshot) writeDeviceDraft(design.id, saved.revision, latest.current);
          else clearDeviceDraft(design.id);
          setDeviceDraft(null);
          setError(null);
          setStatus(latest.current === snapshot ? "saved" : "pending");
        } catch (failure) {
          if (generation !== adoption.current) return false;
          if (failure instanceof StructuredApiError && failure.status === 409) {
            conflicted.current = true;
            clearTimer();
            setStatus("conflict");
          } else {
            const kept = writeDeviceDraft(design.id, revision.current, latest.current);
            const message = failure instanceof Error ? failure.message : t`The design couldn't be saved.`;
            setStatus("error");
            setError(kept ? t`${message} Your changes are kept on this device until it saves.` : message);
          }
          return false;
        }
      } while (queued.current);
      return true;
    }).finally(() => {
      inFlight.current = null;
    });
    return inFlight.current;
  }, [canEdit, clearTimer, client, design.id]);

  const flush = useCallback(async () => {
    // Edits made while waiting for an autosave still need to reach the server before publishing.
    while (await save()) {
      if (!canEdit || latest.current === persisted.current) return true;
    }
    return false;
  }, [canEdit, save]);

  const schedule = useCallback(() => {
    clearTimer();
    if (conflicted.current) return;
    setStatus("pending");
    timer.current = window.setTimeout(() => void save(), SAVE_DELAY_MS);
  }, [clearTimer, save]);

  const saveOnLeave = useEffectEvent((pageHide: boolean) => {
    if (!canEdit || conflicted.current || latest.current === persisted.current) return;
    if (pageHide) writeDeviceDraft(design.id, revision.current, latest.current);
    void save();
  });
  useEffect(() => {
    mounted.current = true;
    const onPageHide = () => saveOnLeave(true);
    window.addEventListener("pagehide", onPageHide);
    return () => {
      mounted.current = false;
      window.removeEventListener("pagehide", onPageHide);
      if (timer.current !== null) saveOnLeave(false);
      clearTimer();
    };
  }, [clearTimer]);

  // Offer a device copy only while its base still matches the current server revision.
  const deviceDraft = canEdit && storedDraft?.revision === design.revision && storedDraft.revision === revision.current
    ? storedDraft : null;
  const observedRevision = useRef(design.revision);
  useEffect(() => {
    const previous = observedRevision.current;
    if (previous === design.revision) return;
    observedRevision.current = design.revision;
    if (readDeviceDraft(design.id, previous)) clearDeviceDraft(design.id);
    setDeviceDraft(null);
  }, [design.id, design.revision]);

  const update = useCallback((change: (current: CardDocument) => CardDocument, record: RecordMode = true) => {
    if (!mounted.current || !canEdit) return;
    const previous = latest.current;
    const next = change(previous);
    if (next === previous) return;
    if (record !== "join") edits.reset();
    if (record && !(record === "join" && edits.joins(previous, next))) {
      setUndo((stack) => [...stack.slice(-(HISTORY - 1)), previous]);
      setRedo([]);
    }
    latest.current = next;
    setDocument(next);
    schedule();
  }, [canEdit, edits, schedule]);

  const checkpoint = useCallback(() => {
    edits.reset();
    setUndo((stack) => [...stack.slice(-(HISTORY - 1)), latest.current]);
    setRedo([]);
  }, [edits]);

  // Stacks are read from state but changed outside the setState updaters, so React's
  // StrictMode double-invocation cannot push a snapshot twice.
  const undo = useCallback(() => {
    const previous = undoStack[undoStack.length - 1];
    if (!previous) return;
    edits.reset();
    setUndo(undoStack.slice(0, -1));
    setRedo([...redoStack, latest.current]);
    latest.current = previous;
    setDocument(previous);
    schedule();
  }, [edits, undoStack, redoStack, schedule]);

  const redo = useCallback(() => {
    const next = redoStack[redoStack.length - 1];
    if (!next) return;
    edits.reset();
    setRedo(redoStack.slice(0, -1));
    setUndo([...undoStack, latest.current]);
    latest.current = next;
    setDocument(next);
    schedule();
  }, [edits, undoStack, redoStack, schedule]);

  /** Take a server copy as the working copy (after a reset, an import or a reload): local edits are dropped. */
  const adopt = useCallback((fresh: CardDesign) => {
    clearTimer();
    edits.reset();
    adoption.current += 1;
    conflicted.current = false;
    revision.current = fresh.revision;
    latest.current = fresh.document;
    persisted.current = fresh.document;
    setDocument(fresh.document);
    setUndo([]);
    setRedo([]);
    setDeviceDraft(null);
    setStatus("saved");
    setError(null);
  }, [clearTimer, edits]);

  useEffect(() => {
    // A newer server copy can replace the working copy once every local edit has been saved.
    if (design.revision > revision.current && status === "saved") adopt(design);
  }, [adopt, design, status]);

  const reload = useCallback(async () => {
    clearTimer();
    await inFlight.current;
    const key = designKey(design.id);
    try {
      await client.invalidateQueries({ queryKey: key }, { throwOnError: true });
      const fresh = client.getQueryData<CardDesign>(key);
      if (fresh && fresh.revision >= revision.current) {
        clearDeviceDraft(design.id);
        adopt(fresh);
      }
    } catch {
      // Keep the working copy and conflict visible when the server cannot be reached.
    }
  }, [adopt, clearTimer, client, design.id]);

  const restoreDeviceDraft = useCallback(() => {
    if (!deviceDraft || deviceDraft.revision !== revision.current || conflicted.current) return;
    update(() => deviceDraft.document);
    setDeviceDraft(null);
  }, [deviceDraft, update]);
  const discardDeviceDraft = useCallback(() => { clearDeviceDraft(design.id); setDeviceDraft(null); }, [design.id]);

  /** The revision the working copy is based on (for compare-and-swap actions such as a restore). */
  const currentRevision = useCallback(() => revision.current, []);

  return { document, update, adopt, checkpoint, undo, redo, canUndo: undoStack.length > 0, canRedo: redoStack.length > 0,
    status, error, retry: save, reload, flush, currentRevision, deviceDraft, restoreDeviceDraft, discardDeviceDraft };
}
