// Test helper: run code with a throwaway catalogue active, to prove a label is read at call time.
// A label held in a module-level constant was translated when its module was imported, so it stays
// English here; a label built inside a function picks up the catalogue (UX-B P2, module-scope `t`).
import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";

// A valid language tag: `plural` asks Intl for this locale's rules, and Intl refuses "x-pseudo".
export const PSEUDO_LOCALE = "en-x-pseudo";

/** The pseudo translation of an English source message: "Reason" -> "[[Reason]]". */
export const pseudo = (message: string) => `[[${message}]]`;

/** Activates a catalogue translating each given source message to `pseudo(message)` until `deactivate` is called. */
export function activatePseudoLocale(messages: string[]): () => void {
  const previous = i18n.locale;
  i18n.load(PSEUDO_LOCALE, Object.fromEntries(messages.map((message) => [generateMessageId(message), pseudo(message)])));
  i18n.activate(PSEUDO_LOCALE);
  return () => i18n.activate(previous);
}
