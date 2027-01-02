import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";

type Report = (message?: string) => void;
const CommandResultContext = createContext<Report>(() => {});

/** Says how the last command went; no message clears it. */
export const useCommandResult = () => useContext(CommandResultContext);

/**
 * Holds the last command's result above the content that remounts with every new version. The forms inside lose their
 * own "saved" line in that remount, so nobody could tell a saved record from a lost one (screens-09 F7).
 */
export function CommandResultProvider({ children }: { children: ReactNode }) {
  const [result, setResult] = useState<{ message: string }>();
  const line = useRef<HTMLParagraphElement>(null);
  const report = useCallback<Report>((message) => setResult(message ? { message } : undefined), []);
  useEffect(() => { if (result) line.current?.focus(); }, [result]);
  return <CommandResultContext.Provider value={report}>
    {/* Focus moves here and reads it; an announcer copy would read it twice (aud-a11y-r2 F5). */}
    {result ? <p ref={line} tabIndex={-1} className="rounded-xl border border-success bg-success-soft px-3 py-2 text-sm text-success-ink">{result.message}</p> : null}
    {children}
  </CommandResultContext.Provider>;
}
