import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { expect, it } from "vitest";

import { deliveryLabel } from "./publicSurface";

it("resolves the delivery label when the current locale renders it", () => {
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: { [generateMessageId("Online")]: "En ligne" } });
  try {
    expect(deliveryLabel({ delivery_mode: "online" })).toBe("En ligne");
    expect(deliveryLabel({ delivery_mode: null })).toBeNull();
  } finally { i18n.activate(locale); }
});
