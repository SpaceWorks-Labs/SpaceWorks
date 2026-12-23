import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";

import { CapabilityPresetListEditor } from "./CapabilityPresetListEditor";

afterEach(cleanup);

// line-web-02-r7 F2: the editor glued sentences around a lowercased translated noun ("New {0}", "Remove {0} {value}"),
// which German cannot inflect or capitalise. Each kind now has whole sentences with a named placeholder.
it("translates each colour sentence whole, with a named placeholder", () => {
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "de", messages: {
    [generateMessageId("New colour")]: "Neue Farbe",
    [generateMessageId("Add colour")]: "Farbe hinzufügen",
    [generateMessageId("Remove colour {value}")]: "Farbe {value} entfernen",
    [generateMessageId("This colour already exists.")]: "Diese Farbe gibt es schon.",
  } });
  try {
    render(<CapabilityPresetListEditor label="Farben" kind="colour" values={["Rot"]} onChange={() => undefined} />);
    expect(screen.getByRole("textbox", { name: "Neue Farbe" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Farbe Rot entfernen" })).toBeVisible();
    fireEvent.change(screen.getByRole("textbox", { name: "Neue Farbe" }), { target: { value: "rot" } });
    fireEvent.click(screen.getByRole("button", { name: "Farbe hinzufügen" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Diese Farbe gibt es schon.");
  } finally { i18n.activate(locale); }
});

it("keeps the material sentences separate from the colour ones", () => {
  render(<CapabilityPresetListEditor label="Materials" kind="material" values={["Acrylic"]} onChange={() => undefined} />);
  expect(screen.getByRole("textbox", { name: "New material" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Remove material Acrylic" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Add material" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Material cannot be blank.");
});
