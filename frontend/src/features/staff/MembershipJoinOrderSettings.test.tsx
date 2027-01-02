import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AdmissionSettings } from "../members/membershipAdmissionApi";
import { MembershipJoinOrderSettings, setCondition } from "./MembershipJoinOrderSettings";

const value = { join_order: "form_first", form_due_days: 7, auto_approve: false, auto_approval_conditions: [] } as unknown as AdmissionSettings;

describe("join order and automatic approval settings (decision 975)", () => {
  it("shows nothing while both switches are off", () => {
    const { container } = render(<MembershipJoinOrderSettings value={value} features={[]} onChange={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("chooses the order and asks the due days only for request-first", () => {
    const onChange = vi.fn();
    const { rerender } = render(<MembershipJoinOrderSettings value={value} features={["membership.join_order"]} onChange={onChange} />);
    expect(screen.queryByLabelText(/Days to complete the form/)).toBeNull();
    fireEvent.change(screen.getByLabelText(/When is the form asked/), { target: { value: "request_first" } });
    expect(onChange).toHaveBeenCalledWith({ ...value, join_order: "request_first" });
    rerender(<MembershipJoinOrderSettings value={{ ...value, join_order: "request_first" }} features={["membership.join_order"]} onChange={onChange} />);
    fireEvent.change(screen.getByLabelText(/Days to complete the form/), { target: { value: "10" } });
    expect(onChange).toHaveBeenLastCalledWith({ ...value, join_order: "request_first", form_due_days: 10 });
  });

  it("r3 F2: an emptied due-days box hidden by another order is left out of the save, never sent as null", () => {
    const onChange = vi.fn();
    const blank = { ...value, join_order: "request_first", form_due_days: Number.NaN } as AdmissionSettings;
    render(<MembershipJoinOrderSettings value={blank} features={["membership.join_order"]} onChange={onChange} />);
    fireEvent.change(screen.getByLabelText(/When is the form asked/), { target: { value: "form_first" } });
    const sent = onChange.mock.lastCall?.[0] as AdmissionSettings;
    expect(sent.join_order).toBe("form_first");
    expect("form_due_days" in sent).toBe(false);
    expect(JSON.parse(JSON.stringify(sent))).not.toHaveProperty("form_due_days");
  });

  it("builds the typed condition list, including the age range", () => {
    const onChange = vi.fn();
    const on = { ...value, auto_approve: true } as AdmissionSettings;
    render(<MembershipJoinOrderSettings value={on} features={["membership.auto_approval"]} onChange={onChange} />);
    fireEvent.click(screen.getByLabelText("The email address is verified"));
    expect(onChange).toHaveBeenLastCalledWith({ ...on, auto_approval_conditions: [{ type: "verified_email" }] });
    fireEvent.change(screen.getByLabelText("Minimum age (years)"), { target: { value: "18" } });
    expect(onChange).toHaveBeenLastCalledWith({ ...on, auto_approval_conditions: [{ type: "age_range", min: 18 }] });
  });

  it("hides the conditions until automatic approval is ticked", () => {
    const onChange = vi.fn();
    render(<MembershipJoinOrderSettings value={value} features={["membership.auto_approval"]} onChange={onChange} />);
    expect(screen.queryByLabelText("The email address is verified")).toBeNull();
    fireEvent.click(screen.getByLabelText(/Approve applications automatically/));
    expect(onChange).toHaveBeenCalledWith({ ...value, auto_approve: true });
  });

  it("setCondition replaces rather than duplicates", () => {
    const once = setCondition([], { type: "verified_email" }, true);
    expect(setCondition(once, { type: "verified_email" }, true)).toEqual([{ type: "verified_email" }]);
    expect(setCondition(once, { type: "verified_email" }, false)).toEqual([]);
  });
});
