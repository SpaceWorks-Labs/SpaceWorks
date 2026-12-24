import { expect, it } from "vitest";
import { draftAfterSave, keepTyped } from "./keepTyped";

it("takes the server's answer for sent fields and keeps the ones typed after the save started", () => {
  const sent = { name: " Lab ", note: "a", version: 1 };
  expect(keepTyped({ ...sent, note: "ab" }, sent, { name: "Lab", note: "a", version: 2 })).toEqual({ name: "Lab", note: "ab", version: 2 });
});

it("drops sent keys and keeps later ones when the answer is empty, as for write-only secrets", () => {
  expect(keepTyped<Record<string, string>>({ key: "k1", hook: "h2" }, { key: "k1" }, {})).toEqual({ hook: "h2" });
});

it("ends a draft that was saved as it stood, and keeps one typed on after it was sent", () => {
  const sent = { days: "3", version: 1 };
  expect(draftAfterSave(null, sent, sent)).toBeNull();
  expect(draftAfterSave({ ...sent }, sent, { days: "3", version: 2 })).toBeNull();
  expect(draftAfterSave({ ...sent, days: "30" }, sent, { days: "3", version: 2 })).toEqual({ days: "30", version: 2 });
  expect(draftAfterSave([1, 2], [1], [1])).toEqual([1, 2]);
});
