import { t } from "@lingui/core/macro";

type PhotoConsentContext = "join" | "upload" | "profile";

export function PhotoConsent({ context, checked, onChange, className = "" }: {
  context: PhotoConsentContext; checked: boolean; onChange: (checked: boolean) => void; className?: string;
}) {
  const message = context === "join"
    ? t`I agree to my photo being stored privately for my member card and for staff to check it at the door. It is never shown publicly.`
    : context === "upload"
      ? t`I agree to my photo being stored privately for staff to check my card at the door. It is never shown publicly, and it is deleted when this card is revoked.`
      : t`I agree to this photo being stored privately on my member card for staff to check my card at the door. It is never shown publicly, and it is deleted when this card is revoked.`;
  return <label className={`flex items-start gap-3 text-sm text-ink ${className}`}>
    <input type="checkbox" className="mt-0.5 h-5 w-5 shrink-0" checked={checked} onChange={event => onChange(event.target.checked)} />
    <span>{message}</span>
  </label>;
}
