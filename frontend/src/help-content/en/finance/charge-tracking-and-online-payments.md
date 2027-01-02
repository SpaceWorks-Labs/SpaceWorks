---
title: Money owed, online payments and offline receipts
summary: Why a charge is recorded even with no payment provider, what turns the online rail on, and how a cash payment is settled.
order: 5
keywords: webhook, webhook url, signing secret, webhook events, charge tracking, money owed, track money owed, online payments, payments module, stripe, razorpay, cash only, unclaimed, offline settlement, receipt, charges.enabled
actions: manage_events
---
Space Works separates two questions that are easy to confuse: **is a debt recorded?** and **can it be paid online?**

## Recording what people owe

A charge is recorded whenever **Track money owed** is on, plus the switch for that kind of money. These are under **Settings**, **Features**:

- **Track money owed** is the master switch. Off means the space charges for nothing.
- **Track booking charges**, **event charges**, **machine charges**, **membership charges** and **loan charges** each switch one kind of debt. A space with free lending and paid machines can switch off only the loan one.
- Donations and sponsors, and the shop, have their own tracking switches.

All of these are on by default. None of them needs a payment provider: a cash-only space still has a pending charge for each paid booking, event place, machine job, membership dues, deposit and late fee, so there is always something to collect, settle and report on.

## Taking it online

Online payment is an extra rail on top, and it is opt-in. A charge can be paid online only when all of these hold:

1. The **Payments** module is installed.
2. The **Payments** feature (the master switch) is on, and so is the switch for that kind of money.
3. A payment account is set up, either your own or the platform's.

If any is missing, the member sees **Pay at the space** on the charge instead of **Pay now**. Nothing is lost: the debt is still on the member's **Payments** tab. A charge raised before any provider existed is kept as unclaimed and attaches to whichever payment account the first online checkout actually uses.

![Screenshot: Settings, Features, with the Track money owed switches](screenshot:fin-charge-tracking)

## Telling Space Works that a payment arrived

The provider reports each payment to an address of your space, called a webhook. Without it, a charge can stay open after the member has paid.

1. Open **Settings**, then **Payments & billing**, and choose the **Payment provider**.
2. Copy the **webhook URL** shown under the keys.
3. In the provider's dashboard, add a webhook with that address and tick the events listed below.
4. Copy the signing secret the provider shows for the webhook, paste it into **Stripe webhook secret** or **Razorpay webhook secret** in Space Works, and save. With Razorpay you make up this secret yourself and enter the same one on both sides.

### Stripe events

`checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed`, `checkout.session.expired`, `payment_intent.succeeded`, `payment_intent.payment_failed`, `charge.succeeded`, `charge.refunded`, `charge.refund.updated`, `refund.created`, `refund.updated`, `refund.failed`, `charge.dispute.created`, `charge.dispute.updated`, `charge.dispute.closed`, `charge.dispute.funds_withdrawn`, `charge.dispute.funds_reinstated`

Do not leave out the two `async_payment` events: bank debits are reported only by them.

### Razorpay events

`payment_link.paid`, `order.paid`, `payment.captured`, `payment.failed`, `refund.created`, `refund.processed`, `refund.failed`, `payment.dispute.created`, `payment.dispute.under_review`, `payment.dispute.action_required`, `payment.dispute.won`, `payment.dispute.lost`, `payment.dispute.closed`

## Settling a charge you collected yourself

1. Open **Payments** and filter **To collect**.
2. Press **Mark paid** on the row.
3. Choose the method, add the reference and the date received, then press **Save receipt**.

Marking a charge paid always writes a receipt with a method, a reference and a received date. Receipts are never edited or deleted: a mistake is fixed with **Correct receipt**, which adds a correction. See [Payments and offline receipts](help:finance/payments-and-settlements) for pay links, the two-person check, the collection sheet and cash in hand.

## What switching things off does

Switching **Payments** off stops new online checkouts and leaves stored credentials and every existing charge alone. A payment a provider already took is still recorded when its confirmation arrives. The ledger itself, which holds charges, receipts, member history and reports, is always there.

> **Who can do this:** the Space Manager chooses the switches. Staff who record payments, and each area's managers for their own charges, settle charges.
