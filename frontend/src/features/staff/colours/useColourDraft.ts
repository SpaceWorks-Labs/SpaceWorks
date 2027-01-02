import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../../lib/api";
import { brandContrastReport } from "../../../lib/brandColours";
import type { Makerspace } from "../StaffPanels";

export type Look = "light" | "dark" | "system";
type Colours = { primary: string; accent: string; mode: Look };
type ColourWrite = { id: number; slug: string; theme: Record<string, string>; undoOnSuccess: Colours | null };
const SHARED_KEYS = ["makerspaces", "member", "runtime-tenant", "runtime-tenant-origin", "public-makerspaces"];

/** Draft colours, the same contrast verdict the API applies, save, and a one-step undo of the last save. */
export function useColourDraft(makerspace: Makerspace, settings: Makerspace | undefined) {
  const queryClient = useQueryClient();
  const saved = settings?.theme_config ?? {};
  const savedPrimary = typeof saved.primary_color === "string" ? saved.primary_color : "";
  const savedAccent = typeof saved.accent_color === "string" ? saved.accent_color : "";
  const savedMode = saved.mode === "dark" || saved.mode === "system" ? saved.mode : "light";
  const [draft, setDraft] = useState<Colours>({ primary: savedPrimary, accent: savedAccent, mode: savedMode });
  const [undo, setUndo] = useState<Colours | null>(null);
  const writesInFlight = useRef(new Set<number>());
  useEffect(() => { setDraft({ primary: savedPrimary, accent: savedAccent, mode: savedMode }); }, [makerspace.id, savedPrimary, savedAccent, savedMode]);
  useEffect(() => { setUndo(null); }, [makerspace.id]);
  const theme = { ...saved, mode: draft.mode, primary_color: draft.primary.trim(), accent_color: draft.accent.trim() };
  const report = brandContrastReport(theme);
  const blocked = !report.valid || report.failures.length > 0;
  const dirty = theme.primary_color !== savedPrimary || theme.accent_color !== savedAccent || draft.mode !== savedMode;
  const mutation = useMutation({
    mutationFn: (input: ColourWrite) => staffRequest<Makerspace>(`/admin/makerspaces/${input.id}`, {
      method: "PATCH", body: JSON.stringify({ theme_config: input.theme }),
    }),
    onSuccess: (_result, input) => {
      queryClient.invalidateQueries({ queryKey: ["makerspace-settings", input.id] });
      queryClient.invalidateQueries({ queryKey: ["staff", "makerspaces"] });
      queryClient.invalidateQueries({ queryKey: ["tenant-bootstrap", input.slug] });
      for (const key of SHARED_KEYS) void queryClient.invalidateQueries({ queryKey: [key] });
    },
    onSettled: (_result, _error, input) => { writesInFlight.current.delete(input.id); },
  });
  const { reset } = mutation;
  useEffect(() => { reset(); }, [makerspace.id, reset]);
  const write = (input: ColourWrite) => {
    if (input.id !== makerspace.id || mutation.isPending || writesInFlight.current.has(input.id)) return;
    writesInFlight.current.add(input.id);
    mutation.mutate(input, { onSuccess: () => setUndo(input.undoOnSuccess) });
  };
  const submit = (nextTheme: Record<string, string>, undoOnSuccess: Colours | null) =>
    write({ id: makerspace.id, slug: makerspace.slug, theme: nextTheme, undoOnSuccess });
  const save = () => {
    if (!settings || blocked || !dirty) return;
    submit(theme, { primary: savedPrimary, accent: savedAccent, mode: savedMode });
  };
  const undoSave = () => {
    if (!undo) return;
    submit({ ...saved, mode: undo.mode, primary_color: undo.primary, accent_color: undo.accent }, null);
  };
  const failedWrite = mutation.variables;
  const retry = failedWrite && failedWrite.id === makerspace.id ? () => write(failedWrite) : undefined;
  return { draft, setDraft, theme, report, blocked, dirty, mutation, save, undoSave, retry, canUndo: Boolean(undo) && !dirty,
    discard: () => setDraft({ primary: savedPrimary, accent: savedAccent, mode: savedMode }) };
}
