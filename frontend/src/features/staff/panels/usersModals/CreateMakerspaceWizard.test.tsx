import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { CreateMakerspaceModal } from "./CreateMakerspaceModal";
import { makerspacePayload } from "../users/forms";
import type { MakerspaceForm } from "./types";
import { expectNoA11yViolations } from "../../../../test/axe";
import { useOrganizations } from "../../organizationsApi";
vi.mock("../../organizationsApi", () => ({ useOrganizations: vi.fn() }));
beforeEach(() => {
  vi.mocked(useOrganizations, { partial: true }).mockReturnValue({ data: { count: 0, next: null, previous: null, results: [] }, isLoading: false, error: null });
});
vi.mock("../../SpacePackProfilePicker", () => ({ SpacePackProfilePicker: ({ onChange }: { onChange: (profile: { id: number }) => void }) => <button type="button" onClick={() => onChange({ id: 7 })}>Choose pack</button> }));
it("collects identity, profile, hours and pack/modules, deferring the first staff account until creation", async () => {
  const submit = vi.fn();
  function Harness() {
    const [form, setForm] = useState<MakerspaceForm>({ name: "Forge", public_code: "FRGE", slug: "forge", location: "Lab" });
    return <CreateMakerspaceModal open form={form} pending={false} error={null} onChange={setForm} onClose={vi.fn()} onSubmit={() => submit(makerspacePayload(form))} />;
  }
  const { container } = render(<Harness />);
  fireEvent.click(screen.getByLabelText("New organization"));
  fireEvent.click(screen.getByText("Next"));
  fireEvent.change(screen.getByLabelText("Timezone"), { target: { value: "Asia/Kolkata" } });
  fireEvent.change(screen.getByLabelText("Currency"), { target: { value: "inr" } });
  fireEvent.click(screen.getByText("Next")); fireEvent.click(screen.getByText("Choose pack"));
  fireEvent.click(screen.getByLabelText(/Choose module families/)); fireEvent.click(screen.getByLabelText("Events"));
  fireEvent.click(screen.getByText("Next"));
  expect(screen.getByText(/After creating the makerspace, create its first Space Manager account/)).toBeInTheDocument();
  expect(screen.queryByLabelText("First staff email")).not.toBeInTheDocument();
  fireEvent.click(screen.getByText("Next")); expect(submit).not.toHaveBeenCalled();
  await expectNoA11yViolations(container);
  fireEvent.click(screen.getByRole("button", { name: "Create makerspace" }));
  expect(submit).toHaveBeenCalledTimes(1);
  expect(submit.mock.calls[0][0]).toMatchObject({ organization_name: "Forge", install_profile_id: 7, creation_setup: { profile: { timezone: "Asia/Kolkata", default_currency: "inr" }, modules: ["events"] } });
  expect(submit.mock.calls[0][0].creation_setup).not.toHaveProperty("first_staff_invite");
  expect(submit.mock.calls[0][0]).not.toHaveProperty("organization_id");
  expect(submit.mock.calls[0][0].creation_setup.profile).toEqual({ timezone: "Asia/Kolkata", default_currency: "inr" });
});
it("translates the wizard step and identity validation", () => {
  const previous = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: {
    [generateMessageId("Identity")]: "Identité",
    [generateMessageId("Enter a name, a four-character public code and a valid slug.")]: "Vérifiez le nom, le code et le lien.",
  } });
  try {
    render(<CreateMakerspaceModal open form={{ name: "", public_code: "", slug: "", location: "" }}
      pending={false} error={null} onChange={vi.fn()} onClose={vi.fn()} onSubmit={vi.fn()} />);
    const progress = screen.getByText(/^Step 1 of 5: Identité$/);
    expect(progress).toHaveRole("status");
    fireEvent.submit(screen.getByRole("dialog").querySelector("form")!);
    expect(screen.getByRole("alert")).toHaveTextContent("Vérifiez le nom, le code et le lien.");
  } finally { i18n.activate(previous); }
});

it("refuses incomplete identity before advancing", () => {
  const submit = vi.fn();
  render(<CreateMakerspaceModal open form={{ name: "", public_code: "", slug: "", location: "" }} pending={false} error={null} onChange={vi.fn()} onClose={vi.fn()} onSubmit={submit} />);
  fireEvent.submit(screen.getByRole("button", { name: "Next" }).closest('[role="dialog"]')!.querySelector("form")!);
  expect(screen.getByRole("alert")).toHaveTextContent("four-character public code"); expect(submit).not.toHaveBeenCalled();
});
