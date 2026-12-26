import { createContext, useCallback, useContext, useEffect, useId, useMemo, useState, type ReactNode } from "react";
import { useUnsavedWork } from "../../../../../lib/unsavedWork";

type Report = (id: string, dirty: boolean) => void;
const UnsavedStepContext = createContext<Report | null>(null);

/** A wizard step (or a form inside one) says whether it holds edits that are not saved. Outside the wizard it tells the page's own guard. */
export function useReportUnsaved(dirty: boolean) {
  const id = useId();
  const report = useContext(UnsavedStepContext);
  useUnsavedWork(dirty && !report);
  useEffect(() => {
    if (!report) return;
    report(id, dirty);
    return () => report(id, false);
  }, [report, id, dirty]);
}

/** The wizard's side: `unsaved` is true while any mounted form reported edits. A form that unmounts is forgotten. */
export function useUnsavedSteps() {
  const [dirtyIds, setDirtyIds] = useState<readonly string[]>([]);
  const report = useCallback<Report>((id, dirty) => setDirtyIds(current => current.includes(id) === dirty ? current
    : dirty ? [...current, id] : current.filter(other => other !== id)), []);
  return useMemo(() => ({ unsaved: dirtyIds.length > 0, report }), [dirtyIds, report]);
}

export function UnsavedStepProvider({ report, children }: { report: Report; children: ReactNode }) {
  return <UnsavedStepContext.Provider value={report}>{children}</UnsavedStepContext.Provider>;
}
