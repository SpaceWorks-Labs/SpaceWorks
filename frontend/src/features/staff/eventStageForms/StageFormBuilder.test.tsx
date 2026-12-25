import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { StageFormBuilder } from "./StageFormBuilder";
import { defaultStageSettings } from "./StageSettingsFields";
const mutate = vi.hoisted(() => vi.fn());
const saved = vi.hoisted(() => ({ data: undefined as unknown }));
vi.mock("./api", () => ({ stageAdminPath: () => "/admin/events/41/", useStageDefinition: () => ({ data: saved.data }),
  useStageDefinitions: () => ({ data: undefined }),
  useDefinitionCommand: () => ({ mutate, isPending: false }) }));
vi.mock("../EventInviteLimitFields", () => ({ useEventTracks: () => ({ data: { results: [] } }) }));
afterEach(() => { mutate.mockReset(); saved.data = undefined; });
describe("new stage identity", () => {
  it("creates settings first so the server issues the stable form ID before questions are authored", () => {
    render(<StageFormBuilder scope={{ actorId: 1, makerspaceId: 2, eventId: 41 }} allowedActions={["stage_create"]} onCreated={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Checklist" } });
    fireEvent.change(screen.getByLabelText("Slug"), { target: { value: "checklist" } });
    fireEvent.submit(screen.getByRole("button", { name: "Create draft stage" }).closest("form")!);
    expect(mutate).toHaveBeenCalledWith({ path: "/admin/events/41/stage-forms/", method: "POST", body: expect.objectContaining({ expected_version: 0, settings: expect.objectContaining({ title: "Checklist", slug: "checklist" }) }) }, expect.anything());
    expect(mutate.mock.calls[0][0].body).not.toHaveProperty("schema");
    expect(screen.queryByRole("button", { name: "Add question" })).toBeNull();
  });
});
describe("saving an existing stage", () => {
  it("leaves the questions out when they did not change", () => {
    const schema = { schema_version: 2, form_id: "3f0c8a52-7d0e-4c55-9a43-0d3a6f1b2c4d", revision: 1, questions: [] };
    saved.data = { ...defaultStageSettings(), id: 5, version: 3, title: "Checklist", slug: "checklist", state: "published",
      form_id: schema.form_id, schema, allowed_actions: ["stage_edit"] };
    render(<StageFormBuilder scope={{ actorId: 1, makerspaceId: 2, eventId: 41 }} stageFormId={5} allowedActions={[]} onCreated={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Kit list" } });
    fireEvent.submit(screen.getByRole("button", { name: "Save stage form" }).closest("form")!);
    expect(mutate.mock.calls[0][0].body).toMatchObject({ expected_version: 3, settings: { title: "Kit list" } });
    expect(mutate.mock.calls[0][0].body).not.toHaveProperty("schema");
  });
});
