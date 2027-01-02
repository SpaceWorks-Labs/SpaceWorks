import { useEffect } from "react";

import { useUnsavedWork } from "../../../lib/unsavedWork";

/** Registers the editor with the leave guard, and tells a parent that shows its own "unsaved" state. */
export function useUnsavedChanges(dirty: boolean, onDirtyChange?: (dirty: boolean) => void) {
  useEffect(() => { onDirtyChange?.(dirty); return () => onDirtyChange?.(false); }, [dirty, onDirtyChange]);
  useUnsavedWork(dirty);
}
