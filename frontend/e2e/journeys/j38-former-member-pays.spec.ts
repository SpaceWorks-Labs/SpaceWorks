import { expect, test } from "@playwright/test";

import { ownText } from "../helpers";
import { StaffApi, memberApi, memberArea, pendingEventCharge, rowsOf, unique, type MemberPayment } from "../r2";
import { PHONE, expectAudit, expectNoSideScroll, newMember, newPerson } from "./support-a";
import { PaymentStandIn, STANDIN_KEYS, memberChargeRow, requireLocalStack, space } from "./support-b";

// J38 (decision 2382): a person who was removed from the space still sees and pays their own old charge there, and
// nothing else of the member area opens again. A charge for the membership itself, which can buy nothing any more,
// is not owed (0b8ea378d). The provider is the local stand-in of support-b.ts, as in J19.

test("a removed member sees their old charge, pays it online, and stays removed", async ({ browser, request }) => {
  test.setTimeout(240_000);
  requireLocalStack();
  const standIn = new PaymentStandIn(request);
  await standIn.start();
  const staff = await StaffApi.open(request);
  const person = await newMember(staff, "Former");
  const member = await memberApi(request, person.account);
  const myCharges = async () => rowsOf(await member.get<MemberPayment[] | { results: MemberPayment[] }>(
    `/member/makerspaces/${staff.makerspaceId}/payments`));
  const phone = await newPerson(browser, PHONE);
  try {
    // Raised while the rail is off, so registering never asks a provider for a session.
    const { charge } = await pendingEventCharge(staff, member, "J38 old workshop", "20.00");
    await staff.installModules("payments");
    await staff.setFeatures(["payments.enabled", "payments.events"]);
    await staff.reauth();
    const settings = `/admin/makerspace/${staff.makerspaceId}/payment-settings`;
    await staff.patch(settings, {
      provider: "razorpay", razorpay_key_id: STANDIN_KEYS.id,
      razorpay_key_secret: STANDIN_KEYS.secret, razorpay_webhook_secret: STANDIN_KEYS.webhook,
    });
    standIn.useWebhook((await staff.get<{ razorpay_webhook_url: string }>(settings)).razorpay_webhook_url);
    // A paid plan too, so that a membership charge is open when they are removed.
    await staff.enableFeatures("charges.membership");
    const plan = await staff.post<{ id: number }>(`/admin/makerspaces/${staff.makerspaceId}/membership-plans`, {
      name: unique("J38 plan"), interval: "monthly", amount: "12.00", currency: "usd", is_active: true,
    });
    await staff.post(`/admin/memberships/${person.membershipId}/terms`, { plan_id: plan.id });
    await staff.post(`/admin/membership-plans/${plan.id}/archive`);
    const dues = (await myCharges()).find((item) => item.id !== charge.id && item.status === "pending");
    expect(dues, "the plan's first charge is open").toBeTruthy();
    await staff.post(`/admin/memberships/${person.membershipId}/revoke`, { reason: "Left the space (browser journey)" });

    await standIn.attach(phone.context());
    await memberArea(phone, "payments", person.account);
    await expect(ownText(phone, "Your membership here has ended. You can still see and pay your own charges. To ask for a refund, contact the space."))
      .toBeVisible({ timeout: 15_000 });
    await expect(phone.getByRole("link", { name: "Contact the space" })).toBeVisible();
    await expectNoSideScroll(phone);

    const activity = await member.call("GET", `/member/makerspaces/${staff.makerspaceId}/activity`, undefined, false);
    expect(activity.status, "the member pages stay closed").toBe(403);

    expect((await myCharges()).filter((item) => item.id === dues!.id && item.status === "pending"), "no debt for a membership that is over").toEqual([]);
    const refused = await member.call("POST", `/member/makerspaces/${staff.makerspaceId}/payments/${dues!.id}/checkout`, {}, false);
    expect(refused.status, "and it cannot be paid").toBeGreaterThanOrEqual(400);
    expect(refused.status).toBeLessThan(500);

    const row = memberChargeRow(phone, charge.subject_label);
    await row.getByRole("button", { name: "Pay online" }).or(row.getByRole("link", { name: "Pay now" })).click();
    await expect(phone.getByRole("heading", { name: "Test checkout" })).toBeVisible();
    await phone.getByRole("link", { name: "Pay with the test card" }).click();
    await expect(phone.getByRole("heading", { name: "Payment received" })).toBeVisible();
    await phone.goto(space("member/payments"));
    await expect(memberChargeRow(phone, charge.subject_label).getByText("Paid online", { exact: true })).toBeVisible({ timeout: 35_000 });
    await expectAudit(staff, "payment.paid_online", charge.id);
    expect((await myCharges()).find((item) => item.id === charge.id)?.status).toBe("paid_online");
    expect((await staff.membershipOf(person.account)).status, "paying does not bring the membership back").toBe("revoked");
  } finally {
    await standIn.stop();
    await phone.context().close();
    // Other specs raise event charges with the rail off; leave it off for them.
    await staff.setFeatures([], ["payments.events", "charges.membership"]);
  }
});
