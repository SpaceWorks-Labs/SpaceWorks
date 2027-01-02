// CARD-STUDIO-CANVA lane L1 (L2): the canvas fills EVERY field for a real member, falls back to samples for what the server has
// no value for, and never takes a sensitive opt-in tag from the holder values.
import { describe, expect, it } from "vitest";

import { SAMPLE_SHORT } from "./dataFields";
import { previewValues, type PreviewPerson } from "./previewPerson";

const holder: PreviewPerson = { kind: "holder", holder: { id: 5, kind: "member_card", name: "Fathima Shenza", number: "TNK-0099", label: "" } };

describe("previewValues", () => {
  it("without holder values a real holder still gets name, split name and number, the rest are samples (the old behaviour)", () => {
    const values = previewValues(holder);
    expect(values).toMatchObject({ name: "Fathima Shenza", first_name: "Fathima", last_name: "Shenza", number: "TNK-0099", plan: SAMPLE_SHORT.plan });
  });

  it("holder values fill every field the real member has", () => {
    const values = previewValues(holder, { name: "Fathima Shenza", plan: "Gold plan", valid_until: "1 Jan 2030", unit: "Kochi North", space: "Tinkerspace" });
    expect(values).toMatchObject({ plan: "Gold plan", valid_until: "1 Jan 2030", unit: "Kochi North", space: "Tinkerspace" });
  });

  it("an empty real value is truthful (an unset plan is blank, not a sample)", () => {
    expect(previewValues(holder, { plan: "" }).plan).toBe("");
  });

  it("what the server did not send stays a sample, and the sensitive tags stay samples (they are never fetched)", () => {
    const values = previewValues(holder, { plan: "Gold plan" });
    expect(values.venue).toBe(SAMPLE_SHORT.venue);
    expect(values.blood_group).toBe(SAMPLE_SHORT.blood_group);
  });

  it("the picker row's name and number win over the values' (the row is what staff chose)", () => {
    const values = previewValues(holder, { name: "Someone Else", number: "X-1" });
    expect(values.name).toBe("Fathima Shenza");
    expect(values.number).toBe("TNK-0099");
  });

  it("falls back to the values' name and number when the row has none (a masked name)", () => {
    const masked: PreviewPerson = { kind: "holder", holder: { id: 5, kind: "member_card", name: "", number: "", label: "", pii_masked: true } };
    const values = previewValues(masked, { name: "Fathima Shenza", number: "TNK-0099" });
    expect(values).toMatchObject({ name: "Fathima Shenza", number: "TNK-0099", first_name: "Fathima" });
  });

  it("sample people are unchanged, and holder values are ignored for them", () => {
    expect(previewValues({ kind: "short" }, { plan: "Gold plan" })).toBe(SAMPLE_SHORT);
    expect(previewValues({ kind: "sample", id: "alex", long: false }, { plan: "Gold plan" }).plan).toBe(SAMPLE_SHORT.plan);
  });
});
