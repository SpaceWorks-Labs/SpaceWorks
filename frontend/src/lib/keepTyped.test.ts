import { expect, it } from "vitest";
import { changedKeys, changedOnly, draftAfterSave, draftText, keepTyped } from "./keepTyped";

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

it("sends a changed field with the rest of its group, and leaves the others out (screens-04-r4 F1)", () => {
  const loaded = { amount: "200", basis: "flat", room: 1 };
  expect(changedOnly({ ...loaded, amount: "250" }, loaded, [["amount", "basis"]])).toEqual({ amount: "250", basis: "flat" });
  expect(changedOnly({ ...loaded, room: 2 }, loaded, [["amount", "basis"]])).toEqual({ room: 2 });
});

it("tells an unreadable number box (NaN) apart from a stored blank (null), so it stays typed (line-web-04b r5)", () => {
  expect(draftText({ max_attempts: Number.NaN })).not.toBe(draftText({ max_attempts: null }));
  expect(draftText({ quiz: { max_attempts: Number.NaN } })).toBe(draftText({ quiz: { max_attempts: Number.NaN } }));
  expect([...changedKeys({ schema: { max_attempts: Number.NaN } }, { schema: { max_attempts: null } })]).toEqual(["schema"]);
});
