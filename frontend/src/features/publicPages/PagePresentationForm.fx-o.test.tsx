import { render, screen } from "@testing-library/react";
import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { expect, it, vi } from "vitest";
import { PagePresentationForm, pagePaletteChoices } from "./PagePresentationForm";
import type { PageDocument } from "./pageTypes";

it("translates palette names in the public-page editor", () => {
  const before = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: {
    [generateMessageId("Inherit")]: "Hériter",
    [generateMessageId("Warm Yellow")]: "Jaune chaud",
  } });
  try {
    render(<PagePresentationForm document={{ cover_mode: "inherit", accent_choice: "inherit" } as PageDocument}
      assets={[]} disabled={false} choices={pagePaletteChoices} onChange={vi.fn()} />);
    expect(screen.getByRole("radio", { name: "Hériter" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "Jaune chaud" })).toBeVisible();
  } finally { i18n.activate(before); }
});
