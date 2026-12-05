import { t } from "@lingui/core/macro";
import { useId, useState } from "react";

/**
 * UIUX-AUDIT-1.0.0 (UX-A): the camera is not the only way in. Without a camera (a desk kiosk, a laptop, a
 * denied permission) the member types or pastes the code from the tool's label, and a USB scanner that
 * types the code and presses Enter works here too. The value goes to the same scan handler as the camera.
 */
export function ToolCodeEntry({ onCode, disabled = false }: { onCode: (code: string) => void; disabled?: boolean }) {
  const [value, setValue] = useState("");
  const id = useId();
  return <form className="flex min-w-0 flex-wrap items-end gap-2" onSubmit={(event) => {
    event.preventDefault();
    const code = value.trim();
    if (!code || disabled) return;
    onCode(code);
    setValue("");
  }}>
    <label className="grid min-w-0 flex-1 basis-40 gap-1 text-sm font-semibold text-ink" htmlFor={id}>{t`Or type the code on the label`}
      <input id={id} className="desk-input w-full font-normal" autoComplete="off" autoCapitalize="off" spellCheck={false} maxLength={64}
        value={value} disabled={disabled} onChange={(event) => setValue(event.target.value)} />
    </label>
    <button type="submit" className="desk-button" disabled={disabled || !value.trim()}>{t`Use code`}</button>
  </form>;
}
