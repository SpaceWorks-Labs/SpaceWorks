import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { MfaAuthenticatorSection } from "./MfaAuthenticatorSection";
import { switchLabels } from "./mfaFactors";

it("requires confirmation before invalidating codes and sessions", () => {
  const regenerate = vi.fn();
  render(<MfaAuthenticatorSection status={{ available: true, enabled: true, required: false }} hasPasskey={false}
    passkeysOffered password="present" setPassword={vi.fn()} busy={false} onEnroll={vi.fn()} onRegenerate={regenerate} />);
  fireEvent.click(screen.getByRole("button", { name: "Regenerate recovery codes" }));
  expect(screen.getByRole("dialog")).toHaveTextContent("every device, including this one, is signed out");
  expect(regenerate).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Regenerate codes" }));
  expect(regenerate).toHaveBeenCalledTimes(1);
});

it("resolves the factor labels in the current locale after import", () => {
  const before = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: { [generateMessageId("Use a passkey instead")]: "Utiliser une clé d’accès" } });
  try { expect(switchLabels().passkey).toBe("Utiliser une clé d’accès"); }
  finally { i18n.activate(before); }
});
