import { t } from "@lingui/core/macro";
import { useEffect, useState, type ReactNode } from "react";
import { useMutation } from "@tanstack/react-query";
import { Field } from "../../components/ui/Field";
import { CenteredCardLayout } from "../../components/layouts";
import { SegmentedControl } from "../../components/ui";
import { PasswordInput } from "./PasswordInput";
import { publicV1Request } from "../../lib/api";
import { authErrorMessage } from "../../lib/api/authErrorCopy";
import { placeFieldErrors } from "../../lib/api/errors";
import { AccountRestorePhone } from "./AccountRestorePhone";
import { AccountRestoreSocial, readSocialRestoreReturn } from "./AccountRestoreSocial";
import { LiveStatus } from "../../components/ui/LiveStatus";

type Method = "email" | "phone" | "social";

export function AccountRestorePage() {
  const [initial] = useState(() => {
    const params = new URLSearchParams(window.location.hash.slice(1));
    return {
      proof: { email: params.get("email") || "", token: params.get("token") || "" },
      returned: readSocialRestoreReturn(window.location.search, window.location.hash),
    };
  });
  const { proof, returned } = initial;
  useEffect(() => { window.history.replaceState(window.history.state, "", window.location.pathname); }, []);
  const [method, setMethod] = useState<Method>(returned.state ? "social" : "email");
  const switcher = <SegmentedControl label={t`Restore with`} value={method} onChange={next => setMethod(next as Method)} fullWidth
    options={[{ value: "email", label: t`Email link` }, { value: "phone", label: t`Phone` }, { value: "social", label: t`Provider` }]} />;
  if (method === "phone") return <AccountRestorePhone footer={switcher} />;
  if (method === "social") return <AccountRestoreSocial footer={switcher} returned={returned} />;
  return <EmailRestore proof={proof} footer={switcher} />;
}

function EmailRestore({ proof, footer }: { proof: { email: string; token: string }; footer: ReactNode }) {
  const [password, setPassword] = useState("");
  const restore = useMutation({ mutationFn: () => publicV1Request<import("../../generated/api").AccountRestoreResult>(
    "/auth/account/restore/email", { method: "POST", headers: { Authorization: "" }, body: JSON.stringify({ ...proof, new_password: password }) },
  ), onSuccess: () => setPassword("") });
  const errors = placeFieldErrors(restore.error, ["new_password"], authErrorMessage(restore.error, t`Unable to continue.`));
  return <CenteredCardLayout state={{ status: "ready" }} title={t`Restore your account`}
    media={{ icon: "User", tone: "accent" }}
    body={restore.isSuccess ? <LiveStatus>{restore.data.detail}</LiveStatus> : t`You can come back before the archive deadline and before identity removal starts. Choose a new password. Previous memberships, sessions and device access remain revoked.`}
    primary={restore.isSuccess ? { label: t`Return to sign-in`, href: "/member" } : {
      label: t`Restore account`, pending: restore.isPending, disabled: !proof.email || !proof.token,
      disabledReason: t`Open the complete restore link from your recovery email.`,
      onClick: () => (document.getElementById("account-restore-form") as HTMLFormElement)?.requestSubmit(),
    }}
    escape={!restore.isSuccess ? { label: t`Return to sign-in`, href: "/member" } : undefined}
    footer={!restore.isSuccess ? footer : undefined}
    content={!restore.isSuccess ? <form id="account-restore-form" className="grid gap-4" onSubmit={event => {
      event.preventDefault(); if (!restore.isPending && proof.email && proof.token) restore.mutate();
    }}>
      <Field label={t`New password`} error={errors.on("new_password")}><PasswordInput autoComplete="new-password" required maxLength={128} value={password} onChange={event => setPassword(event.target.value)} /></Field>
      {errors.general ? <p role="alert" className="text-sm text-danger">{errors.general}</p> : null}
      {!proof.token ? <LiveStatus>{t`Open the restore link from your recovery email. To request a fresh link, use password recovery on the sign-in page. Signed up with a phone or a provider? Choose that option below.`}</LiveStatus> : null}
      <button type="submit" disabled={restore.isPending} hidden aria-hidden="true" tabIndex={-1} />
    </form> : undefined} />;
}
