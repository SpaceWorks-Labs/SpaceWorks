import { photoConsentText, type PhotoConsentContext } from "./photoConsentVersion";

/** The photo-storage consent box. Its text is versioned (`photoConsentVersion.ts`): a finalise sends that version. */
export function PhotoConsent({ context, checked, onChange, className = "" }: {
  context: PhotoConsentContext; checked: boolean; onChange: (checked: boolean) => void; className?: string;
}) {
  return <label className={`flex items-start gap-3 text-sm text-ink ${className}`}>
    <input type="checkbox" className="mt-0.5 h-5 w-5 shrink-0" checked={checked} onChange={event => onChange(event.target.checked)} />
    <span>{photoConsentText(context)}</span>
  </label>;
}
