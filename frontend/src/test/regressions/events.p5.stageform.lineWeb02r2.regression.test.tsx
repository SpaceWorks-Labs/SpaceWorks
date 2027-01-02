// line-web-02 round 2, P5-F7 and F8: the staged form editor keeps pending edits, and the unsaved-changes guard prompts only for real navigation.
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { StageForm } from "../../features/events/stagedForms/StageForm";
import { useUnsavedChanges } from "../../features/events/stagedForms/UnsavedChanges";
import { guardedRouter } from "../guardedRouter";
import type { StageResponse } from "../../features/events/stagedForms/types";

const mocked = vi.hoisted(() => ({ response: {} as StageResponse }));
vi.mock("../../features/events/stagedForms/api", () => ({ stagePath: () => "/member/makerspaces/2/events/41",
  useStageResponse: () => ({ data: mocked.response }), useStageCommand: () => ({ mutate: vi.fn(), isPending: false, error: null }) }));
vi.mock("../../features/events/stagedForms/uploads", () => ({ useFormUploads: () => ({ busy: false, upload: vi.fn() }) }));
vi.mock("../../features/accountSavedDetails/RegistrationSavedDetails", () => ({
  useRegistrationSavedDetails: () => ({ data: undefined, isPending: false, error: null }),
  SaveIntentNotice: () => null, FormSaveIntentsNotice: () => null }));

const scope = { actorId: 1, makerspaceId: 2, eventId: 41 };
const response = (version: number, answer?: string): StageResponse => ({ id: 111, version, state: "draft", allowed_actions: ["stage_save", "stage_submit"],
  event_date_revision: 1, selected_revision: null,
  assignment: { id: 7, stage_form_id: 11, title: "School details", version: 3, state: "open", due_at: "2099-12-10T10:00:00Z", opens_at: "2020-12-01T00:00:00Z",
    due_revision: 1, required: true, pinned_form_revision_id: 72, response_id: 111, response_version: version, blocked_actions: [] },
  schema: { schema_version: 2, form_id: "stage-11", revision: 1, questions: [{ id: "school", type: "short_text", label: "School", required: true }] },
  answers: { answers: answer === undefined ? [] : [{ id: "school", value: answer }] } } as unknown as StageResponse);

describe("P5-F7 staged form editor identity", () => {
  it("P5-F7 stays mounted when a refreshed response arrives, keeping pending edits", () => {
    mocked.response = response(2);
    const { rerender } = render(<StageForm scope={scope} responseId={111} />);
    fireEvent.change(screen.getByRole("textbox", { name: "School" }), { target: { value: "my pending edit" } });
    mocked.response = response(3, "server copy");
    rerender(<StageForm scope={scope} responseId={111} />);
    expect(screen.getByRole("textbox", { name: "School" })).toHaveValue("my pending edit");
    expect(screen.getByText("You have unsaved answers.")).toBeVisible();
  });
  it("P5-F7 merges the refreshed answers while the form is clean", () => {
    mocked.response = response(2);
    const { rerender } = render(<StageForm scope={scope} responseId={111} />);
    mocked.response = response(3, "server copy");
    rerender(<StageForm scope={scope} responseId={111} />);
    expect(screen.getByRole("textbox", { name: "School" })).toHaveValue("server copy");
  });
});

describe("P5-F8 unsaved-changes link guard", () => {
  const page = (tree: ReactNode) => {
    const { router, ui } = guardedRouter(tree, ["/edit"]);
    render(ui);
    return router;
  };
  function Guard() {
    useUnsavedChanges(true);
    return <><Link to="/elsewhere">Elsewhere</Link><Link to="#section">Same page</Link><Link to="/elsewhere" target="_blank">New tab</Link><a href="/file.pdf" download onClick={event => event.preventDefault()}>Download</a></>;
  }
  const click = (name: string, init: MouseEventInit = {}) => fireEvent.click(screen.getByRole("link", { name }), { button: 0, ...init });

  it("P5-F8 asks before leaving through an ordinary link, and cancels the navigation on refusal", async () => {
    const router = page(<Guard />);
    click("Elsewhere");
    expect(await screen.findByRole("dialog", { name: "Leave without saving?" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(router.state.location.pathname).toBe("/edit");
  });
  it.each([
    ["a hash link to the same page", "Same page", {}],
    ["a link that opens a new tab", "New tab", {}],
    ["a download link", "Download", {}],
    ["a ctrl-click", "Elsewhere", { ctrlKey: true }],
    ["a meta-click", "Elsewhere", { metaKey: true }],
    ["a shift-click", "Elsewhere", { shiftKey: true }],
  ])("P5-F8 does not prompt for %s", async (_label, name, init) => {
    page(<Guard />);
    click(name, init);
    await act(() => new Promise(done => setTimeout(done, 120)));
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
