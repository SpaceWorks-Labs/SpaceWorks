import { expect, it } from "vitest";
import { scannerConsoleLinks } from "./scannerConsoleLinks";

const hrefs = (label: Parameters<typeof scannerConsoleLinks>[0]) =>
  Object.fromEntries(scannerConsoleLinks(label).map(({ action, href }) => [action, href]));

it("links a container to its own drawer and contents (screens-09 F20)", () => {
  expect(hrefs({ target: { type: "box", id: 9, label: "B" }, allowed_actions: ["contents", "move_container", "record_scan", "revoke", "view"] })).toEqual({
    view: "/admin/containers?container=9", contents: "/admin/containers?container=9&containerTab=contents", record_scan: "/admin/scanner" });
});

it("sends a direct handout's return to its own row and leaves self-checkout to the borrower", () => {
  expect(hrefs({ target: { type: "product", id: 4, name: "Tape" }, allowed_actions: ["checkout", "return", "view"],
    active_loan: { request_id: 1, loan_id: 5, source: "self_checkout", borrower_display: "Ada", due_at: null } })).toEqual({
    view: "/admin/inventory?item=4", return: "/admin/direct-handout?loan=5" });
});
