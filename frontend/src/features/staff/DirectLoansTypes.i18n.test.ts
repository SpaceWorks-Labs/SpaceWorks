import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { expect, it } from "vitest";
import { bookingSectionKindLabel } from "../bookings/bookingWebsiteTypes";
import { labelForTarget } from "./DirectLoansTypes";

it("P5-F3: scanned-target chips and booking section kinds are Lingui messages, not English literals", () => {
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: {
    [generateMessageId("Item: {name}")]: "Article : {name}",
    [generateMessageId("Unit: {product} | {tag} | {status}")]: "Unité : {product} | {tag} | {status}",
    [generateMessageId("Available")]: "Disponible",
    [generateMessageId("Gallery")]: "Galerie",
  } });
  try {
    expect(labelForTarget({ type: "product", id: 1, name: "Drill" }, "?")).toBe("Article : Drill");
    expect(labelForTarget({ type: "asset", id: 2, asset_tag: "D-1", product: "Drill", status: "available" }, "?")).toBe("Unité : Drill | D-1 | Disponible");
    expect(bookingSectionKindLabel("gallery")).toBe("Galerie");
  } finally { i18n.activate(locale); }
});

it("P5-F3: English output keeps the same shape, with a readable asset status", () => {
  expect(labelForTarget({ type: "asset", id: 2, asset_tag: "D-1", product: "Drill", status: "available" }, "?")).toBe("Unit: Drill | D-1 | Available");
  expect(labelForTarget({ type: "box", id: 3, label: "", code: "BX1" }, "?")).toBe("Container: BX1");
});
