import { ph, t } from "@lingui/core/macro";
import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { staffRequest } from "../../lib/api";
import { ActionControl, ConfirmDialog, ErrorBlock } from "../../components/ui";
import { HANDLE_PATTERN, HANDLE_PATTERN_ATTR } from "../profile/publicProfileApi";
import { editorBase, type PageOperation } from "./pageApi";
import { pageInput, pageLabel } from "./documentDefaults";
import type { EditorState, PageOwner } from "./pageTypes";
import { LiveStatus } from "../../components/ui/LiveStatus";

export function PageHandleForm({ state, owner, disabled, run }: { state: EditorState; owner: PageOwner; disabled: boolean; run: (input: PageOperation) => void }) {
  const [handle, setHandle] = useState(state.handle ?? "");
  const [releaseVersion, setReleaseVersion] = useState<number | null>(null);
  const current = state.handle ?? "";
  const hintId = useId();
  const valid = HANDLE_PATTERN.test(handle);
  // The browser explains a bad `pattern` only on submit, and the submit is blocked, so the rule is written under the
  // field and the blocked Claim says why (line-web-04a-r2 F8). A busy editor (`disabled`) needs no reason.
  const claimReason = disabled ? undefined : !valid ? t`Use a handle that follows the rule above.`
    : handle === state.handle ? t`This is already the page's handle.` : undefined;
  const availability = useMutation({ mutationFn: (name: string) => staffRequest<import("../../generated/api").HandleAvailability>(`${editorBase(owner)}handle-availability/?handle=${encodeURIComponent(name)}`, { cache: "no-store" }) });
  return <section className="grid gap-3" aria-label={t`Public handle`}>
    <h3 className="title-section">{t`Public handle`}</h3>
    <p className="text-sm text-muted">{state.handle ? t`Current handle: /${current}. Changes and retired-name reservations last 30 days. Releasing the handle also unpublishes the page.`
      : t`Current handle: Not claimed. Changes and retired-name reservations last 30 days. Releasing the handle also unpublishes the page.`}</p>
    <form className="grid gap-3" onSubmit={e => { e.preventDefault(); if (!disabled && HANDLE_PATTERN.test(handle) && handle !== state.handle) run({ action: "handle", version: state.version, handle: handle.toLowerCase() }); }}>
      <label className={pageLabel}>{t`Handle`}<input className={pageInput} required minLength={3} maxLength={30} pattern={HANDLE_PATTERN_ATTR} disabled={disabled} value={handle} onChange={e => { setHandle(e.target.value.toLowerCase()); availability.reset(); }} autoCapitalize="none" autoCorrect="off" spellCheck={false} aria-describedby={hintId} /></label>
      <p id={hintId} className="text-sm text-muted">{t`3 to 30 characters: small letters, numbers, dots, underscores and hyphens. Start and end with a letter or number.`}</p>
      <div className="flex flex-wrap items-center gap-2"><button className="desk-button" type="button" disabled={disabled || availability.isPending || !valid} onClick={() => availability.mutate(handle)}>{t`Check availability`}</button>
        <ActionControl submit action={{ label: state.handle ? t`Rename handle` : t`Claim handle`, disabled: disabled || !valid || handle === state.handle,
          disabledReason: claimReason }} />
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
