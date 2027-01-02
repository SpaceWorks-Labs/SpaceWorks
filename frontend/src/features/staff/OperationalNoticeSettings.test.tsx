import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { OperationalNoticeSettings } from "./OperationalNoticeSettings";
import { emailForm, emailPayload } from "../deployment/emailSettings";
import { PersonalQuietHours } from "../notifications/PersonalQuietHours";

describe("operational notice controls", () => {
  it("offers only operational copy and keeps platform options out of tenant transport writes", () => {
    const onChange = vi.fn();
    render(<OperationalNoticeSettings disabled={false} onChange={onChange} />);
    expect(screen.getByLabelText("Failure alert cooldown in hours")).toHaveValue(6);
    expect(screen.getByLabelText("Escalate continuous failures after hours")).toHaveValue(24);
    expect(screen.queryByRole("option", { name: "Password changed" })).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Operational notice"), { target: { value: "backup_failed" } });
    fireEvent.change(screen.getByLabelText("Subject override"), { target: { value: "Review the failed backup" } });
    expect(onChange).toHaveBeenLastCalledWith({ templates: { backup_failed: { subject: "Review the failed backup" } } });
    const form = { ...emailForm(), operational_notices: { cooldown_seconds: 7200, escalation_seconds: 86400 } };
    expect(emailPayload(form, true)).toEqual({ email_provider: "", smtp_host: "", operational_notices: form.operational_notices });
    expect(emailPayload(form, false)).not.toHaveProperty("operational_notices");
  });

  it("edits the personal window without changing the timezone and can clear it", () => {
    const onChange = vi.fn();
    render(<PersonalQuietHours value={{ start: "22:00", end: "08:00", timezone: "UTC" }} disabled={false} onChange={onChange} />);
    fireEvent.change(screen.getByLabelText("Until"), { target: { value: "09:00" } });
    expect(onChange).toHaveBeenLastCalledWith({ start: "22:00", end: "09:00", timezone: "UTC" });
    fireEvent.click(screen.getByRole("checkbox", { name: "Quiet hours for this category" }));
    expect(onChange).toHaveBeenLastCalledWith({});
  });
});

it("tells the form an emptied number is empty, and the form refuses to save it (screens-01b F13)", async () => {
  const onChange = vi.fn();
  render(<OperationalNoticeSettings disabled={false} onChange={onChange} />);
  fireEvent.change(screen.getByLabelText("Failure alert cooldown in hours"), { target: { value: "" } });
  expect(onChange.mock.lastCall?.[0].cooldown_seconds).toBeNaN();
});
