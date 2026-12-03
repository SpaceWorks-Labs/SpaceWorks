import { t } from "@lingui/core/macro";
import { useRef } from "react";
import { useMutation } from "@tanstack/react-query";

import { ErrorText } from "../../../components/ui";
import { isRetryable } from "../../../lib/api/errors";
import { capabilityOn } from "../../../lib/features";
import { guestErrorText, guestStaffApi } from "../api";
import { GuestPassScanResult, isGuestPassToken } from "./GuestPassScan";
import { LogoLoader } from "../../../components/LogoLoader";

type Space = { id: number; enabled_modules?: string[]; enabled_features?: string[] };

/**
 * The staff scanner hands a guest-pass QR (`gp1.…`) to the pass check instead of the QR-label
 * resolver (decision 223 L4). Only while guest passes are on; the server also needs manage_members.
 * `intercept` returns true when it took the value.
 */
export function useGuestPassScanIntercept(space: Space) {
  const enabled = capabilityOn(space, "membership.guest_passes");
  const checking = useRef(false);
  const scan = useMutation({ mutationFn: ({ spaceId, token }: { spaceId: number; token: string }) => guestStaffApi.scan(spaceId, token) });
  const check = (value: string) => {
    if (checking.current) return;
    checking.current = true;
    scan.mutate({ spaceId: space.id, token: value.trim() }, { onSettled: () => { checking.current = false; } });
  };
  const intercept = (value: string) => {
    if (!enabled || !isGuestPassToken(value)) { if (scan.data || scan.error) scan.reset(); return false; }
    check(value);
    return true;
  };
  const current = scan.variables?.spaceId === space.id ? scan.variables : null;
  const panel = enabled && current && (scan.isPending || scan.data || scan.error) ? <div className="grid gap-2">
    {scan.isPending ? <LogoLoader label={t`Checking guest pass…`} size={48} className="min-h-16 py-3" /> : null}
    {scan.data ? <GuestPassScanResult result={scan.data} /> : null}
    {scan.error ? <ErrorText message={guestErrorText(scan.error)}
      onRetry={isRetryable(scan.error) ? () => check(current.token) : undefined} /> : null}
  </div> : null;
  return { intercept, panel };
}
