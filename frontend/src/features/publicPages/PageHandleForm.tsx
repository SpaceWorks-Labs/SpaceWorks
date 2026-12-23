import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { staffRequest } from "../../lib/api";
import { ConfirmDialog, ErrorBlock } from "../../components/ui";
import { HANDLE_PATTERN, HANDLE_PATTERN_ATTR } from "../profile/publicProfileApi";
import { editorBase, type PageOperation } from "./pageApi";
import { pageInput, pageLabel } from "./documentDefaults";
import type { EditorState, PageOwner } from "./pageTypes";
import { LiveStatus } from "../../components/ui/LiveStatus";

export function PageHandleForm({ state, owner, disabled, run }: { state: EditorState; owner: PageOwner; disabled: boolean; run: (input: PageOperation) => void }) {
  const [handle, setHandle] = useState(state.handle ?? "");
  const [releaseVersion, setReleaseVersion] = useState<number | null>(null);
  const current = state.handle ?? "";
  const availability = useMutation({ mutationFn: (name: string) => staffRequest<import("../../generated/api").HandleAvailability>(`${editorBase(owner)}handle-availability/?handle=${encodeURIComponent(name)}`, { cache: "no-store" }) });
  return <section className="grid gap-3" aria-label={t`Public handle`}>
    <h3 className="title-section">{t`Public handle`}</h3>
    <p className="text-sm text-muted">{state.handle ? t`Current handle: /${current}. Changes and retired-name reservations last 30 days. Releasing the handle also unpublishes the page.`
      : t`Current handle: Not claimed. Changes and retired-name reservations last 30 days. Releasing the handle also unpublishes the page.`}</p>
    <form className="grid gap-3" onSubmit={e => { e.preventDefault(); if (!disabled && HANDLE_PATTERN.test(handle) && handle !== state.handle) run({ action: "handle", version: state.version, handle: handle.toLowerCase() }); }}>
      <label className={pageLabel}>{t`Handle`}<input className={pageInput} required minLength={3} maxLength={30} pattern={HANDLE_PATTERN_ATTR} disabled={disabled} value={handle} onChange={e => { setHandle(e.target.value.toLowerCase()); availability.reset(); }} autoCapitalize="none" autoCorrect="off" spellCheck={false} /></label>
      <div className="flex flex-wrap gap-2"><button className="desk-button" type="button" disabled={disabled || availability.isPending || !HANDLE_PATTERN.test(handle)} onClick={() => availability.mutate(handle)}>{t`Check availability`}</button>
        <button className="desk-button" type="submit" disabled={disabled || !HANDLE_PATTERN.test(handle) || handle === state.handle}>{state.handle ? t`Rename handle` : t`Claim handle`}</button>
        {state.handle ? <button className="desk-button-danger-outline" type="button" disabled={disabled} onClick={() => setReleaseVersion(state.version)}>{t`Release handle and unpublish`}</button> : null}
      </div>
    </form>
    <ConfirmDialog open={releaseVersion !== null} tone="danger" title={t`Release this handle and unpublish?`}
      message={t`The public address stops working. Your draft and history are kept. The released name is reserved for 30 days.`}
      confirmLabel={t`Release handle and unpublish`} onCancel={() => setReleaseVersion(null)}
      onConfirm={() => {
        if (disabled || releaseVersion === null) return;
        setReleaseVersion(null);
        run({ action: "release_handle", version: releaseVersion });
      }} />
    {availability.data ? <LiveStatus className="text-sm">{availability.data.available ? t`/${ph({ handle: availability.data.handle })} is available. Claiming checks availability again.`
      : t`/${ph({ handle: availability.data.handle })} is unavailable.`}</LiveStatus> : null}
    {availability.error ? <ErrorBlock error={availability.error}
      onRetry={!disabled && !availability.isPending ? () => availability.mutate(handle) : undefined} /> : null}
  </section>;
}
